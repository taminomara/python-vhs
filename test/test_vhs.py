import functools
import io
import logging
import os
import pathlib
import re
import shutil
import sys
import time
import types

import github
import pytest
import requests
import requests.adapters
import urllib3

import vhs

vhs._get_repo = functools.lru_cache()(vhs._get_repo)  # ty: ignore[invalid-assignment]
vhs._get_releases = functools.lru_cache()(vhs._get_releases)  # ty: ignore[invalid-assignment]


@pytest.fixture(scope="session", autouse=True)
def setup_logging():
    vhs._logger.setLevel(logging.DEBUG)


@pytest.mark.xfail(
    sys.platform != "darwin", reason="system VHS installation is broken there :("
)
def test_system_vhs(tmpdir):
    system_vhs = shutil.which("vhs")
    assert system_vhs is not None, "vhs should be installed on your system to run tests"

    detected_vhs = vhs.resolve(cache_path=tmpdir)
    assert detected_vhs._vhs_path == pathlib.Path(system_vhs)

    _do_vhs_test(
        detected_vhs,
        tmpdir,
        system_vhs,
        shutil.which("ffmpeg"),
    )


@pytest.mark.linux
def test_system_vhs_unavailable(tmpdir):
    cache_path = pathlib.Path(tmpdir)
    detected_vhs = vhs.resolve(cache_path=cache_path, env={"PATH": os.defpath})

    [vhs_dir] = cache_path.glob("vhs-*")
    [ffmpeg_dir] = cache_path.glob("ffmpeg-*")
    assert detected_vhs._vhs_path == vhs_dir / "vhs"
    assert detected_vhs._path.startswith(str(cache_path))
    assert not (cache_path / "ttyd").exists()
    assert not list(cache_path.glob(".tmp-*"))

    _do_vhs_test(detected_vhs, tmpdir, vhs_dir / "vhs", ffmpeg_dir / "ffmpeg")


def _fake_binary(path: pathlib.Path, output: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho '{output}'\n")
    path.chmod(0o755)


def _fake_cache(cache_path: pathlib.Path, vhs_versions, ffmpeg_versions):
    for version in vhs_versions:
        _fake_binary(cache_path / f"vhs-{version}" / "vhs", f"vhs version v{version}")
    for version in ffmpeg_versions:
        _fake_binary(
            cache_path / f"ffmpeg-{version}" / "ffmpeg", f"ffmpeg version n{version}"
        )


def _fake_system(tmp_path: pathlib.Path, vhs_version, ffmpeg_version) -> str:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    if vhs_version:
        _fake_binary(bin_dir / "vhs", f"vhs version v{vhs_version} (abcdef0)")
    if ffmpeg_version:
        _fake_binary(
            bin_dir / "ffmpeg",
            f"ffmpeg version {ffmpeg_version} Copyright (c) 2000-2026",
        )
    return str(bin_dir)


@pytest.mark.linux
@pytest.mark.parametrize(
    ("kwargs", "expected_vhs", "expected_ffmpeg"),
    [
        ({}, "2.10.0", "9.1"),
        ({"max_version": "4"}, "3.0.0", "9.1"),
        ({"min_version": "2.0", "max_version": "2.10"}, "2.1.0", "9.1"),
        ({"version": "v2.0"}, "2.0.0", "9.1"),
        ({"ffmpeg_min_version": "8", "ffmpeg_max_version": "9"}, "2.10.0", "8.1.4"),
        ({"ffmpeg_version": "8.1.0"}, "2.10.0", "8.1"),
    ],
)
def test_cached_newest_matching(tmp_path, kwargs, expected_vhs, expected_ffmpeg):
    tmp_path = tmp_path.resolve()
    _fake_cache(
        tmp_path,
        ["1.0.0", "2.0.0", "2.1.0", "2.10.0", "3.0.0"],
        ["7.1", "8.1", "8.1.4", "9.1"],
    )

    detected_vhs = vhs.resolve(cache_path=tmp_path, env={"PATH": os.defpath}, **kwargs)

    assert detected_vhs._vhs_path == tmp_path / f"vhs-{expected_vhs}" / "vhs"
    assert detected_vhs._path.split(os.pathsep)[:2] == [
        str(tmp_path / f"vhs-{expected_vhs}"),
        str(tmp_path / f"ffmpeg-{expected_ffmpeg}"),
    ]


@pytest.mark.linux
@pytest.mark.darwin
@pytest.mark.parametrize(
    ("ffmpeg_version", "kwargs"),
    [
        ("n8.1.4-3-gdda796fddf-20261205", {"ffmpeg_min_version": "8"}),
        ("7.1.1-3ubuntu5", {"ffmpeg_version": "7.1.1"}),
        ("N-129547-gf9808ae2ce-20261205", {}),
    ],
)
def test_system_pair(tmp_path, ffmpeg_version, kwargs):
    path = _fake_system(tmp_path, "2.0.0", ffmpeg_version)

    detected_vhs = vhs.resolve(
        cache_path=tmp_path / "cache", env={"PATH": path}, **kwargs
    )

    assert detected_vhs._vhs_path == tmp_path / "bin" / "vhs"
    assert detected_vhs._path == path


@pytest.mark.linux
@pytest.mark.parametrize(
    ("ffmpeg_version", "kwargs"),
    [
        (None, {}),
        ("n8.1.4-3-gdda796fddf-20261205", {"ffmpeg_min_version": "9"}),
        ("N-129547-gf9808ae2ce-20261205", {"ffmpeg_min_version": "8"}),
        ("n8.1.4-3-gdda796fddf-20261205", {"version": "2.1.0"}),
    ],
)
def test_system_pair_unusable(tmp_path, ffmpeg_version, kwargs):
    path = _fake_system(tmp_path, "2.0.0", ffmpeg_version)
    cache_path = (tmp_path / "cache").resolve()
    _fake_cache(cache_path, ["2.0.0", "2.1.0"], ["9.1"])

    detected_vhs = vhs.resolve(cache_path=cache_path, env={"PATH": path}, **kwargs)

    assert detected_vhs._vhs_path == cache_path / "vhs-2.1.0" / "vhs"
    assert detected_vhs._path.split(os.pathsep) == [
        str(cache_path / "vhs-2.1.0"),
        str(cache_path / "ffmpeg-9.1"),
        path,
    ]


@pytest.mark.linux
@pytest.mark.darwin
@pytest.mark.parametrize(
    ("vhs_version", "ffmpeg_version", "kwargs", "error"),
    [
        (None, "8.1.4", {}, r"^VHS is not installed on your system; "),
        (
            "1.0.0",
            "8.1.4",
            {},
            (
                r"^you have VHS 1\.0\.0, but a version between 2\.0\.0 and 3\.0\.0 "
                r"is required; "
            ),
        ),
        (
            "3.1.0",
            "8.1.4",
            {},
            (
                r"^you have VHS 3\.1\.0, but a version between 2\.0\.0 and 3\.0\.0 "
                r"is required; see installation instructions"
            ),
        ),
        ("2.0.0", None, {}, r"^ffmpeg is not installed on your system; "),
        (
            "2.0.0",
            "n8.1.4-3-gdda796fddf",
            {"ffmpeg_version": "9.1"},
            r"^you have ffmpeg 8\.1\.4, but version 9\.1 is required; ",
        ),
    ],
)
def test_system_pair_errors(tmp_path, vhs_version, ffmpeg_version, kwargs, error):
    path = _fake_system(tmp_path, vhs_version, ffmpeg_version)

    with pytest.raises(vhs.VhsError, match=error):
        vhs.resolve(
            cache_path=tmp_path / "cache", env={"PATH": path}, install=False, **kwargs
        )


@pytest.mark.linux
@pytest.mark.darwin
@pytest.mark.parametrize(
    ("vhs_version", "hint"),
    [
        (None, "run `brew install vhs` to install it, or see"),
        ("1.0.0", "run `brew upgrade vhs` to upgrade it, or see"),
        ("3.1.0", "see"),
    ],
)
def test_brew_hint(tmp_path, monkeypatch, vhs_version, hint):
    monkeypatch.setattr(sys, "platform", "darwin")
    path = _fake_system(tmp_path, vhs_version, "8.1.4")

    with pytest.raises(
        vhs.VhsError,
        match=rf"; {re.escape(hint)} installation instructions at "
        r"https://github\.com/charmbracelet/vhs#installation$",
    ):
        vhs.resolve(cache_path=tmp_path / "cache", env={"PATH": path})


def _remove_home(monkeypatch):
    import pwd

    for name in ["HOME", "XDG_CACHE_HOME", "PYTHON_VHS_CACHE_PATH"]:
        monkeypatch.delenv(name, raising=False)

    def getpwuid(uid):
        raise KeyError(uid)

    monkeypatch.setattr(pwd, "getpwuid", getpwuid)


@pytest.mark.linux
@pytest.mark.darwin
def test_system_pair_without_home(tmp_path, monkeypatch):
    path = _fake_system(tmp_path, "2.0.0", "8.1.4")
    _remove_home(monkeypatch)

    detected_vhs = vhs.resolve(env={"PATH": path})

    assert detected_vhs._vhs_path == tmp_path / "bin" / "vhs"


@pytest.mark.linux
@pytest.mark.parametrize("cause", ["no_home", "file_in_the_way"])
def test_unusable_cache_path(tmp_path, monkeypatch, cause):
    if cause == "no_home":
        _remove_home(monkeypatch)
        cache_path = None
    else:
        (tmp_path / "file").touch()
        cache_path = tmp_path / "file" / "cache"

    with pytest.raises(
        vhs.VhsError,
        match=r"^cache directory is unusable: .+; set \$PYTHON_VHS_CACHE_PATH or pass "
        r"cache_path to use another one$",
    ):
        vhs.resolve(cache_path=cache_path, env={"PATH": os.defpath})


@pytest.mark.linux
@pytest.mark.parametrize(
    ("script", "error"),
    [
        (
            "echo 'vhs version v1.0.0'",
            (
                r"^vhs install failed: downloaded binary has version 1\.0\.0, "
                r"but a version between 2\.0\.0 and 3\.0\.0 is required$"
            ),
        ),
        ("exit 1", r"^vhs install failed: downloaded binary doesn't run$"),
    ],
)
def test_install_rejects_bad_binary(tmp_path, monkeypatch, script, error):
    name = "vhs_2.0.0_Linux_x86_64"
    asset = types.SimpleNamespace(
        name=f"{name}.tar.gz", browser_download_url="https://example.invalid/"
    )
    monkeypatch.setattr(vhs, "_find_release_asset", lambda *_: ("2.0.0", asset))

    def download(asset, dest, *_):
        (dest / "src" / name).mkdir(parents=True)
        (dest / "src" / name / "vhs").write_text(f"#!/bin/sh\n{script}\n")
        return pathlib.Path(
            shutil.make_archive(str(dest / name), "gztar", dest / "src")
        )

    monkeypatch.setattr(vhs, "_download_asset", download)
    cache_path = tmp_path / "cache"

    with pytest.raises(vhs.VhsError, match=error):
        vhs.resolve(cache_path=cache_path, env={"PATH": os.defpath})

    assert list(cache_path.iterdir()) == []


def _set_age(path: pathlib.Path, days: int):
    timestamp = time.time() - days * 24 * 60 * 60
    os.utime(path, (timestamp, timestamp))


@pytest.mark.linux
def test_resolve_sweeps_cache(tmp_path):
    tmp_path = tmp_path.resolve()
    _fake_cache(tmp_path, ["1.0.0", "1.5.0", "2.0.0", "2.1.0"], ["7.1", "8.1", "8.1.4"])
    for name in [".tmp-new", ".tmp-old", "unrelated"]:
        (tmp_path / name).mkdir()
    _set_age(tmp_path / ".tmp-old", days=2)
    for name in ["vhs-1.5.0", "ffmpeg-8.1"]:
        _set_age(tmp_path / name, days=5)
    for name in ["vhs-1.0.0", "vhs-2.0.0", "vhs-2.1.0", "ffmpeg-7.1", "ffmpeg-8.1.4"]:
        _set_age(tmp_path / name, days=40)
    _set_age(tmp_path / "unrelated", days=40)

    detected_vhs = vhs.resolve(cache_path=tmp_path, env={"PATH": os.defpath})

    assert detected_vhs._vhs_path == tmp_path / "vhs-2.1.0" / "vhs"
    assert sorted(entry.name for entry in tmp_path.iterdir()) == [
        ".tmp-new",
        "ffmpeg-8.1",
        "ffmpeg-8.1.4",
        "unrelated",
        "vhs-1.5.0",
        "vhs-2.1.0",
    ]
    for name in ["vhs-2.1.0", "ffmpeg-8.1.4"]:
        assert time.time() - (tmp_path / name).stat().st_mtime < 60


def _release(*names, draft=False, prerelease=False):
    assets = [
        types.SimpleNamespace(
            name=name, browser_download_url=f"https://example.invalid/{name}"
        )
        for name in names
    ]
    return types.SimpleNamespace(draft=draft, prerelease=prerelease, assets=assets)


_VHS_RELEASES = [
    _release("vhs_2.0.1_Linux_x86_64.tar.gz", draft=True),
    _release(
        "vhs_2.0.0_Darwin_x86_64.tar.gz",
        "vhs_2.0.0_Linux_arm64.tar.gz",
        "vhs_2.0.0_Linux_x86_64.tar.gz",
        "vhs_2.0.0_Linux_x86_64.tar.gz.sbom.json",
    ),
    _release("vhs_0.12.2_Linux_x86_64.tar.gz"),
    _release("vhs_0.12.1_Linux_x86_64.tar.gz"),
]

_FFMPEG_RELEASES = [
    _release("ffmpeg-n10.0-linux64-gpl-10.0.tar.xz", prerelease=True),
    _release(
        "ffmpeg-master-latest-linux64-gpl.tar.xz",
        "ffmpeg-n8.1-latest-linux64-gpl-8.1.tar.xz",
        "ffmpeg-n9.1-latest-linux64-gpl-9.1.tar.xz",
    ),
    _release(
        "ffmpeg-N-129547-gf9808ae2ce-linux64-gpl.tar.xz",
        "ffmpeg-n8.1.4-3-gdda796fddf-linux64-gpl-8.1.tar.xz",
        "ffmpeg-n8.1.4-3-gdda796fddf-linux64-gpl-shared-8.1.tar.xz",
        "ffmpeg-n8.1.4-3-gdda796fddf-linux64-lgpl-8.1.tar.xz",
        "ffmpeg-n8.1.4-3-gdda796fddf-linuxarm64-gpl-8.1.tar.xz",
        "ffmpeg-n9.1-10-g918444b930-linux64-gpl-shared-9.1.tar.xz",
        "ffmpeg-n9.1-10-g918444b930-linux64-gpl-9.1.tar.xz",
    ),
    _release(
        "ffmpeg-n8.1.4-1-gaaaaaaaaaa-linux64-gpl-8.1.tar.xz",
        "ffmpeg-n9.1-2-gbbbbbbbbbb-linux64-gpl-9.1.tar.xz",
    ),
    _release(
        "ffmpeg-n6.1.2-21-gac60bc2bb0-linux64-gpl-6.1.tar.xz",
        "ffmpeg-n7.1-184-gdc07f98934-linux64-gpl-7.1.tar.xz",
    ),
]


@pytest.mark.parametrize(
    ("tool", "releases", "spec", "expected"),
    [
        (vhs._VHS, _VHS_RELEASES, {}, "vhs_2.0.0_Linux_x86_64.tar.gz"),
        (
            vhs._VHS,
            _VHS_RELEASES,
            {"max_version": "2"},
            "vhs_0.12.2_Linux_x86_64.tar.gz",
        ),
        (
            vhs._VHS,
            _VHS_RELEASES,
            {"exact": "0.12.1"},
            "vhs_0.12.1_Linux_x86_64.tar.gz",
        ),
        (
            vhs._FFMPEG,
            _FFMPEG_RELEASES,
            {},
            "ffmpeg-n9.1-10-g918444b930-linux64-gpl-9.1.tar.xz",
        ),
        (
            vhs._FFMPEG,
            _FFMPEG_RELEASES,
            {"max_version": "9"},
            "ffmpeg-n8.1.4-3-gdda796fddf-linux64-gpl-8.1.tar.xz",
        ),
        (
            vhs._FFMPEG,
            _FFMPEG_RELEASES,
            {"exact": "7.1.0"},
            "ffmpeg-n7.1-184-gdc07f98934-linux64-gpl-7.1.tar.xz",
        ),
    ],
)
def test_find_release_asset(monkeypatch, tool, releases, spec, expected):
    monkeypatch.setattr(vhs, "_get_repo", lambda api, name: None)
    monkeypatch.setattr(vhs, "_get_releases", lambda repo: releases)

    _, asset = vhs._find_release_asset(None, tool, vhs._VersionSpec(**spec))  # ty: ignore[invalid-argument-type]

    assert asset.name == expected


def test_find_release_asset_none_matching(monkeypatch):
    monkeypatch.setattr(vhs, "_get_repo", lambda api, name: None)
    monkeypatch.setattr(vhs, "_get_releases", lambda repo: _FFMPEG_RELEASES)
    spec = vhs._VersionSpec(min_version="8.2", max_version="9.1")

    with pytest.raises(
        vhs.VhsError,
        match=r"unable to find ffmpeg release for a version between 8\.2 and 9\.1",
    ):
        vhs._find_release_asset(None, vhs._FFMPEG, spec)  # ty: ignore[invalid-argument-type]


def test_download_uses_retry(tmp_path, monkeypatch):
    asset = types.SimpleNamespace(
        name="vhs_2.0.0_Linux_x86_64.tar.gz",
        browser_download_url="https://example.invalid/vhs.tar.gz",
    )
    used_retries = []

    def send(self, request, **kwargs):
        used_retries.append(self.max_retries)
        response = requests.Response()
        response.status_code = 200
        response.raw = io.BytesIO(b"data")
        response.request = request
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)

    retry = urllib3.Retry(3)
    vhs._download_asset(asset, tmp_path, "vhs", 15, retry, vhs.ProgressReporter())  # ty: ignore[invalid-argument-type]

    assert used_retries == [retry]
    assert (tmp_path / asset.name).read_bytes() == b"data"


@pytest.mark.linux
@pytest.mark.parametrize(
    ("env_token", "explicit", "expected"),
    [
        (" env-token\n", None, "env-token"),
        (" env-token\n", "explicit-token", "explicit-token"),
        ("", None, None),
    ],
)
def test_auth(tmp_path, monkeypatch, env_token, explicit, expected):
    _fake_cache(tmp_path, ["2.0.0"], ["8.1"])
    monkeypatch.setenv("GITHUB_TOKEN", env_token)
    used_auth = []
    monkeypatch.setattr(
        github, "Github", lambda **kwargs: used_auth.append(kwargs["auth"])
    )

    vhs.resolve(
        cache_path=tmp_path,
        env={"PATH": os.defpath},
        auth=github.Auth.Token(explicit) if explicit else None,
    )

    [auth] = used_auth
    if expected is None:
        assert auth is None
    else:
        assert isinstance(auth, github.Auth.Token)
        assert auth.token == expected


def test_move_into_place_lost_race(tmp_path):
    dst = tmp_path / "vhs-2.0.0"
    _fake_binary(dst / "vhs", "2.0.0")
    src = tmp_path / "staged"
    _fake_binary(src / "vhs", "2.0.0-other")

    vhs._move_into_place(src, dst)

    assert "2.0.0-other" not in (dst / "vhs").read_text()


@pytest.mark.linux
@pytest.mark.darwin
@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"PYTHON_VHS_CACHE_PATH": "/x", "XDG_CACHE_HOME": "/y"}, "/x"),
        ({"XDG_CACHE_HOME": "/y"}, "/y/python-vhs"),
        ({"XDG_CACHE_HOME": "y"}, "~/.cache/python-vhs"),
        ({}, "~/.cache/python-vhs"),
    ],
)
def test_default_cache_path(monkeypatch, env, expected):
    monkeypatch.delenv("PYTHON_VHS_CACHE_PATH", raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)

    assert vhs.default_cache_path() == pathlib.Path(expected).expanduser()


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        (
            {"min_version": "2.0.0", "max_version": "v2.0.0"},
            r"^min_version must be less than max_version, got 2\.0\.0 and 2\.0\.0$",
        ),
        (
            {"min_version": "3.0.0"},
            r"^min_version must be less than max_version, got 3\.0\.0 and 3\.0\.0$",
        ),
        (
            {"ffmpeg_min_version": "9", "ffmpeg_max_version": "8.1"},
            r"^ffmpeg_min_version must be less than ffmpeg_max_version",
        ),
        (
            {"version": "2.0.0", "min_version": "2.0.0"},
            r"^version can't be combined with min_version or max_version$",
        ),
        (
            {"ffmpeg_version": "8.1", "ffmpeg_max_version": "9"},
            r"^ffmpeg_version can't be combined with ffmpeg_min_version",
        ),
        ({"version": "2.0.0-rc1"}, r"^invalid version: '2\.0\.0-rc1'$"),
    ],
)
def test_invalid_versions(tmp_path, kwargs, error):
    with pytest.raises(vhs.VhsError, match=error):
        vhs.resolve(cache_path=tmp_path, **kwargs)


@pytest.mark.darwin
@pytest.mark.win32
def test_system_vhs_unavailable_fail(tmpdir):
    with pytest.raises(vhs.VhsError, match=r"VHS is not installed on your system"):
        vhs.resolve(cache_path=tmpdir, env={"PATH": os.defpath})


@pytest.mark.linux
@pytest.mark.darwin
@pytest.mark.win32
def test_system_vhs_outdated_fail(tmpdir):
    with pytest.raises(vhs.VhsError, match=r"version 9999\.0\.0"):
        vhs.resolve(cache_path=tmpdir, version="9999.0.0")


def _do_vhs_test(
    detected_vhs: vhs.Vhs,
    tmpdir,
    vhs_path,
    ffmpeg_path,
):
    which = "where" if sys.platform == "win32" else "which"

    res = _run_inline(
        detected_vhs,
        f"""
        Type "{which} vhs"
        Enter
        Sleep 500ms
        Type "{which} ffmpeg"
        Enter
        Sleep 500ms
        """,
        tmpdir,
    )

    assert _path_in_res(vhs_path, res)
    assert _path_in_res(ffmpeg_path, res)


def _path_in_res(s, res) -> bool:
    s, res = str(s), str(res)
    if sys.platform == "win32":
        s, res = s.lower(), res.lower()
    return s in res.replace("\n", "").replace("\r", "")


def _run(detected_vhs: vhs.Vhs, tape: str, tmpdir, **kwargs) -> str:
    tape = f"Output `{tmpdir / 'out.txt'}`\n" + tape

    tape_file = tmpdir / "input.tape"
    with open(tape_file, "w") as f:
        f.write(tape)

    detected_vhs.run(tape_file, tmpdir / "out.gif", **kwargs)

    with open(tmpdir / "out.txt") as f:
        return f.read()


def _run_inline(detected_vhs: vhs.Vhs, tape: str, tmpdir, **kwargs) -> str:
    tape = f"Output `{tmpdir / 'out.txt'}`\n" + tape

    detected_vhs.run_inline(tape, tmpdir / "out.gif", **kwargs)

    with open(tmpdir / "out.txt") as f:
        return f.read()


@pytest.mark.parametrize("runner", [_run, _run_inline])
def test_env(tmpdir, runner):
    var_name = "%SOME_VAR%" if sys.platform == "win32" else "$SOME_VAR"
    res = runner(
        vhs.resolve(cache_path=tmpdir, env={**os.environ, "SOME_VAR": "SOME_TEXT"}),
        f"""
        Type "echo {var_name}"
        Enter
        Sleep 500ms
        """,
        tmpdir,
    )

    assert "SOME_TEXT" in res

    var_name_1 = "%SOME_VAR_1%" if sys.platform == "win32" else "$SOME_VAR_1"
    var_name_2 = "%SOME_VAR_2%" if sys.platform == "win32" else "$SOME_VAR_2"
    res = runner(
        vhs.resolve(cache_path=tmpdir, env={**os.environ, "SOME_VAR_1": "SOME_TEXT"}),
        f"""
        Type "echo {var_name_1}"
        Enter
        Sleep 500ms
        Type "echo {var_name_2}"
        Enter
        Sleep 500ms
        """,
        tmpdir,
        env={**os.environ, "SOME_VAR_2": "OTHER_TEXT"},
    )

    assert "SOME_TEXT" not in res
    assert "OTHER_TEXT" in res


@pytest.mark.parametrize("runner", [_run, _run_inline])
def test_cwd(tmpdir, runner):
    pwd = "cd" if sys.platform == "win32" else "pwd"

    cwd1 = tmpdir / "cwd1"
    cwd1.mkdir()

    res = runner(
        vhs.resolve(cache_path=tmpdir, cwd=cwd1),
        f"""
        Type "{pwd}"
        Enter
        Sleep 500ms
        """,
        tmpdir,
    )

    assert _path_in_res(cwd1, res)

    cwd2 = tmpdir / "cwd2"
    cwd2.mkdir()

    res = runner(
        vhs.resolve(cache_path=tmpdir, cwd=cwd1),
        f"""
        Type "{pwd}"
        Enter
        Sleep 500ms
        """,
        tmpdir,
        cwd=cwd2,
    )

    assert not _path_in_res(cwd1, res)
    assert _path_in_res(cwd2, res)


@pytest.mark.linux
def test_progress(tmpdir, capsys):
    vhs.resolve(
        cache_path=tmpdir,
        env={"PATH": os.defpath},
        reporter=vhs.DefaultProgressReporter(),
    )

    err: str = capsys.readouterr().err

    assert "resolving ffmpeg" in err
    assert "downloading ffmpeg" in err
    assert "processing ffmpeg" in err
    assert "ttyd" not in err
    assert "resolving vhs" in err
    assert "downloading vhs" in err
    assert "processing vhs" in err
    assert err.endswith("\n")
