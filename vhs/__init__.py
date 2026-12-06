"""
Python-VHS is a tiny python wrapper around VHS_,
a tool by charm_ that renders terminal commands into GIFs.

This package searches for VHS and its dependencies
in system's ``PATH``, and invokes them.
On Linux, if VHS is not found in the system,
Python-VHS can download necessary binaries from GitHub.

.. _VHS: https://github.com/charmbracelet/vhs

.. _charm: https://charm.sh/


Quickstart
----------

Install VHS:

.. code-block:: console

    $ pip install vhs

Then resolve VHS binary and run it:

.. skip: next

.. code-block:: python

    import vhs

    vhs_runner = vhs.resolve()
    vhs_runner.run("./example.tape", "./example.gif")

Or run VHS from command line:

.. code-block:: console

    $ python -m vhs --help


Reference
---------

The entry point of the package is the :func:`resolve` function.
It searches for an installed VHS, checks its version, downloads
a new one if necessary, and returns a :class:`Vhs` object
through which you can invoke the found VHS binary:

.. autofunction:: resolve

.. autofunction:: default_cache_path

.. autoclass:: Vhs
   :members:

In case of an error, VHS raises a :class:`VhsError` or its subclass:

.. autoclass:: VhsError

.. autoclass:: VhsRunError

By default, the :func:`resolve` function silently detects or installs VHS,
without printing anything (it may emit warning log messages
to the ``"vhs"`` logger).

You can display installation progress by passing a :class:`ProgressReporter`.
Specifically, there's :class:`DefaultProgressReporter` which will cover
most basic cases:

.. autoclass:: ProgressReporter
   :members:

.. autoclass:: DefaultProgressReporter

"""

from __future__ import annotations

import dataclasses
import datetime
import logging
import os
import pathlib
import platform
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import typing as _t

import github
import github.GitReleaseAsset
import github.Repository
import requests
import requests.adapters
import urllib3

_logger = logging.getLogger("vhs")

from vhs._version import *  # noqa: F403

__all__ = [
    "DefaultProgressReporter",
    "ProgressReporter",
    "Vhs",
    "VhsError",
    "VhsRunError",
    "resolve",
]


_PathLike = _t.Union[str, os.PathLike[str]]


class VhsError(Exception):
    """
    Raised when VHS is unavailable, or when installation fails.

    """


class VhsRunError(VhsError, subprocess.CalledProcessError):
    """
    Raised when VHS process fails.

    """

    def __str__(self):
        if self.returncode and self.returncode < 0:
            try:
                returncode = f"signal {signal.Signals(-self.returncode)}"
            except ValueError:
                returncode = f"unknown signal {self.returncode}"
        else:
            returncode = f"code {self.returncode}"

        msg = f"VHS run failed with {returncode}"
        stderr = self.stderr
        if self.stderr:
            if isinstance(stderr, bytes):
                stderr = stderr.decode("utf-8", errors="replace")
            msg += f"\n\nStderr:\n{stderr}"
        stdout = self.stdout
        if self.stdout:
            if isinstance(stdout, bytes):
                stdout = stdout.decode("utf-8", errors="replace")
            msg += f"\n\nStdout:\n{stdout}"
        return msg


@_t.final
class Vhs:
    """
    Interface for a VHS installation.

    Do not create directly, use :func:`resolve` instead.

    """

    def __init__(
        self,
        *,
        _vhs_path: pathlib.Path,
        _path: str,
        _quiet: bool = True,
        _env: _t.Optional[_t.Dict[str, str]] = None,
        _cwd: _t.Optional[_PathLike] = None,
    ):
        self._vhs_path = _vhs_path
        self._path = _path
        self._quiet = _quiet
        self._env = _env
        self._cwd = _cwd

    def run(
        self,
        input_path: _PathLike,
        output_path: _t.Optional[_PathLike] = None,
        *,
        quiet: _t.Optional[bool] = True,
        env: _t.Optional[_t.Dict[str, str]] = None,
        cwd: _t.Optional[_PathLike] = None,
    ):
        """
        Renter the given VHS file.

        :param input_path:
            path to a tape file.
        :param output_path:
            path to the output file.
            By default, puts output to whichever path is set in the tape.
        :param quiet:
            redefine ``quiet`` for this invocation. (see :func:`resolve`).
        :param env:
            redefine ``env`` for this invocation. (see :func:`resolve`).
        :param cwd:
            redefine ``cmd`` for this invocation. (see :func:`resolve`).

        :raises VhsRunError: VHS process failed with non-zero return code.

        """

        if quiet is None:
            quiet = self._quiet

        if env is None:
            env = self._env
        if env is None:
            env = os.environ.copy()
        else:
            env = env.copy()
        env["PATH"] = self._path

        if cwd is None:
            cwd = self._cwd

        args: _t.List[_t.Union[str, _PathLike]] = [self._vhs_path]
        capture_output = False
        if quiet:
            args += ["-q"]
            capture_output = True
        if output_path:
            args += ["-o", output_path]
        args += [input_path]

        try:
            _logger.debug("running VHS with args %r", args)
            subprocess.run(
                args,
                capture_output=capture_output,
                env=env,
                cwd=cwd,
                check=True,
            )
        except subprocess.CalledProcessError as e:
            raise VhsRunError(
                e.returncode,
                e.cmd,
                e.output,
                e.stderr,
            ) from None

    def run_inline(
        self,
        input_text: str,
        output_path: _t.Optional[_PathLike] = None,
        *,
        quiet: _t.Optional[bool] = True,
        env: _t.Optional[_t.Dict[str, str]] = None,
        cwd: _t.Optional[_PathLike] = None,
    ):
        """
        Like :meth:`~Vhs.run`, but accepts tape contents rather than a file.

        :param input_text:
            contents of a tape.
        :param output_path:
            path to the output file.
            By default, puts output to whichever path is set in the tape.
        :param quiet:
            redefine ``quiet`` for this invocation (see :func:`resolve`).
        :param env:
            redefine ``env`` for this invocation (see :func:`resolve`).
        :param cwd:
            redefine ``cmd`` for this invocation (see :func:`resolve`).

        :raises VhsRunError: VHS process failed with non-zero return code.

        """

        with tempfile.TemporaryDirectory() as d:
            tmp_file = pathlib.Path(d) / "input.tape"
            tmp_file.write_text(input_text)
            self.run(
                input_path=tmp_file,
                output_path=output_path,
                quiet=quiet,
                env=env,
                cwd=cwd,
            )


class ProgressReporter:
    """
    Interface for reporting installation progress.

    """

    def start(self):
        """
        Called when installation starts.

        """

    def progress(self, desc: str, dl_size: int, total_size: int, speed: float, /):
        """
        Called to update current progress.

        :param desc:
            description of the currently performed operation.
        :param dl_size:
            when the installer downloads files, this number indicates
            number of bytes downloaded so far. Otherwise, it is set to zero.
        :param total_size:
            when the installer downloads files, this number indicates
            total number of bytes to download. Otherwise, it is set to zero.
        :param speed:
            when the installer downloads files, this number indicates
            current downloading speed, in bytes per second. Otherwise,
            it is set to zero.

        """

    def finish(self, exc_type, exc_val, exc_tb):
        """
        Called when installation finishes.

        """


class DefaultProgressReporter(ProgressReporter):
    """
    Default reporter that prints progress to stderr.

    """

    _prev_len = 0

    def __init__(self, stream: _t.Optional[_t.TextIO] = None):
        self.stream = stream or sys.stderr

    def progress(self, desc: str, dl_size: int, total_size: int, speed: float, /):
        desc = self.format_desc(desc)

        if total_size:
            desc += self.format_progress(dl_size, total_size, speed)

        self.write(desc.ljust(self._prev_len) + "\r")

        self._prev_len = len(desc)

    def finish(self, exc_type, exc_val, exc_tb):
        if exc_val:
            self.progress(f"vhs installation failed: {exc_val}", 0, 0, 0)
            self.write("\n")
        elif self._prev_len > 0:
            self.progress("vhs installed", 0, 0, 0)
            self.write("\n")

    def format_desc(self, desc: str) -> str:
        return desc

    def format_progress(self, dl_size: int, total_size: int, speed: float) -> str:
        dl_size_mb = dl_size / 1024**2
        total_size_mb = total_size / 1024**2
        speed_mb = speed / 1024**2

        return f": {dl_size_mb:.1f}/{total_size_mb:.1f}MB - {speed_mb:.2f}MB/s"

    def write(self, msg: str):
        self.stream.write(msg)
        self.stream.flush()


def resolve(
    *,
    version: str | None = None,
    min_version: str | None = None,
    max_version: str | None = None,
    ffmpeg_version: str | None = None,
    ffmpeg_min_version: str | None = None,
    ffmpeg_max_version: str | None = None,
    cache_path: _t.Optional[_PathLike] = None,
    quiet: bool = True,
    env: _t.Optional[_t.Dict[str, str]] = None,
    cwd: _t.Optional[_PathLike] = None,
    install: bool = True,
    reporter: ProgressReporter = ProgressReporter(),
    timeout: int = 15,
    retry: _t.Optional[urllib3.Retry] = None,
    auth: github.Auth.Auth | None = None,
) -> "Vhs":
    """
    Find system VHS and ffmpeg installations, or download them from GitHub.

    Pre-installed VHS and ffmpeg are used if both are found, and their versions
    fit. Otherwise, use the newest suitable versions from ``cache_path``,
    or download them there.

    Automatic download only works on 64-bit Linux.
    MacOS users will be presented with an instruction to use ``brew``,
    and other systems users will get a link to installation guides.

    :param version:
        exact VHS version to use. Can't be combined with ``min_version``
        or ``max_version``.
    :param min_version:
        minimal VHS version required, 2.0.0 by default. VHS before 2.0.0
        also needs ``ttyd``, which is not installed automatically.
    :param max_version:
        VHS version must be lower than this one, 3.0.0 by default.
    :param ffmpeg_version:
        exact ffmpeg version to use. Can't be combined with
        ``ffmpeg_min_version`` or ``ffmpeg_max_version``. Note that only
        recent ffmpeg builds are available for download.
    :param ffmpeg_min_version:
        minimal ffmpeg version required. Not limited if `None`.
    :param ffmpeg_max_version:
        ffmpeg version must be lower than this one. Not limited if `None`.
    :param cache_path:
        directory where VHS and ffmpeg are downloaded to, see
        :func:`default_cache_path` for the default. It must be used only
        by Python-VHS: versions that weren't used for 30 days, and leftovers
        of interrupted downloads, are removed from it.
    :param quiet:
        if true (default), any output from the VHS binary is hidden.
    :param env:
        overrides environment variables for the VHS process.
    :param cwd:
        overrides current working directory for the VHS process.
    :param install:
        if false, disables installing VHS and ffmpeg from GitHub.
    :param reporter:
        a hook that will be called to inform user about installation
        progress. See :class:`ProgressReporter` for API documentation,
        and :class:`DefaultProgressReporter` for an example.
    :param timeout:
        timeout in seconds for connecting to GitHub APIs.
    :param retry:
        retry policy for reading from GitHub and downloading releases.
        The default retry polity uses exponential backoff
        to avoid rate limiting.
    :param auth:
        authentication method for downloading releases from GitHub.
        If set to `None`, uses ``$GITHUB_TOKEN`` if it's set. Otherwise,
        requests to GitHub's API will be rate limited.
    :return:
        resolved VHS installation.
    :raises VhsError:
        VHS not available or installation failed.

    """

    vhs_spec = _VersionSpec.make(
        "",
        version,
        min_version,
        max_version,
        _DEFAULT_MIN_VERSION,
        _DEFAULT_MAX_VERSION,
    )
    ffmpeg_spec = _VersionSpec.make(
        "ffmpeg_", ffmpeg_version, ffmpeg_min_version, ffmpeg_max_version
    )

    if retry is None:
        retry = urllib3.Retry(10, backoff_factor=0.1)

    if auth is None and (token := os.environ.get("GITHUB_TOKEN", "").strip()):
        auth = github.Auth.Token(token)

    reporter.start()
    try:
        vhs_path, path = _check_and_install(
            vhs_spec,
            ffmpeg_spec,
            cache_path,
            _get_path(env),
            install,
            reporter,
            timeout,
            retry,
            auth,
        )
    finally:
        reporter.finish(*sys.exc_info())

    return Vhs(
        _vhs_path=vhs_path,
        _path=path,
        _quiet=quiet,
        _env=env,
        _cwd=cwd,
    )


def default_cache_path() -> pathlib.Path:
    """
    Return default path where VHS binaries should be downloaded to.

    This is ``$PYTHON_VHS_CACHE_PATH`` if it's set. Otherwise, it's ``python-vhs``
    in the user's cache directory, which is ``$XDG_CACHE_HOME``, or ``~/.cache``
    if ``$XDG_CACHE_HOME`` is not set.

    """

    if path := os.environ.get("PYTHON_VHS_CACHE_PATH", None):
        return pathlib.Path(path)
    cache_home = os.environ.get("XDG_CACHE_HOME", "")
    if not os.path.isabs(cache_home):
        return pathlib.Path.home() / ".cache" / "python-vhs"
    return pathlib.Path(cache_home) / "python-vhs"


def _get_path(env: _t.Optional[_t.Dict[str, str]]) -> str:
    path = (env or {}).get("PATH", None)
    if path is None:
        path = os.environ.get("PATH", None)
    if path is None:
        try:
            path = os.confstr("CS_PATH")
        except (AttributeError, ValueError):
            pass
    if path is None:
        path = os.defpath or ""
    return path


_DEFAULT_MIN_VERSION = "2.0.0"
_DEFAULT_MAX_VERSION = "3.0.0"

_VERSION_RE = re.compile(r"\d+(?:\.\d+)*")


def _version_tuple(version: str) -> _t.Tuple[int, ...]:
    parts = [int(c) for c in version.split(".")]
    # So that 8.1 == 8.1.0.
    while parts and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _normalize_version(name: str, version: str | None) -> str | None:
    if version is None:
        return None
    normalized = version.removeprefix("v")
    if not _VERSION_RE.fullmatch(normalized):
        raise VhsError(f"invalid {name}: {version!r}")
    return normalized


@dataclasses.dataclass(frozen=True)
class _VersionSpec:
    exact: str | None = None
    min_version: str | None = None
    max_version: str | None = None

    @classmethod
    def make(
        cls,
        prefix: str,
        exact: str | None,
        min_version: str | None,
        max_version: str | None,
        default_min_version: str | None = None,
        default_max_version: str | None = None,
    ) -> _VersionSpec:
        exact = _normalize_version(f"{prefix}version", exact)
        min_version = _normalize_version(f"{prefix}min_version", min_version)
        max_version = _normalize_version(f"{prefix}max_version", max_version)
        if exact and (min_version or max_version):
            raise VhsError(
                f"{prefix}version can't be combined with "
                f"{prefix}min_version or {prefix}max_version"
            )
        if not exact:
            min_version = min_version or default_min_version
            max_version = max_version or default_max_version
        if (
            min_version
            and max_version
            and _version_tuple(max_version) <= _version_tuple(min_version)
        ):
            raise VhsError(
                f"{prefix}min_version must be less than {prefix}max_version, "
                f"got {min_version} and {max_version}"
            )
        return cls(exact, min_version, max_version)

    @property
    def is_any(self) -> bool:
        return not (self.exact or self.min_version or self.max_version)

    def matches(self, version: str) -> bool:
        version_tuple = _version_tuple(version)
        if self.exact:
            return version_tuple == _version_tuple(self.exact)
        if self.min_version and version_tuple < _version_tuple(self.min_version):
            return False
        if self.max_version and version_tuple >= _version_tuple(self.max_version):
            return False
        return True

    def is_too_new(self, version: str) -> bool:
        if not _VERSION_RE.fullmatch(version):
            return False
        version_tuple = _version_tuple(version)
        if self.exact:
            return version_tuple > _version_tuple(self.exact)
        if self.max_version:
            return version_tuple >= _version_tuple(self.max_version)
        return False

    def describe(self) -> str:
        if self.exact:
            return f"version {self.exact}"
        if self.min_version and self.max_version:
            return f"a version between {self.min_version} and {self.max_version}"
        if self.min_version:
            return f"version {self.min_version} or newer"
        if self.max_version:
            return f"a version older than {self.max_version}"
        return "any version"


@dataclasses.dataclass(frozen=True)
class _Tool:
    name: str
    label: str
    repo: str
    asset_re: re.Pattern[str]
    version_args: _t.Tuple[str, ...]
    version_re: re.Pattern[str]
    bin_subdir: str
    install_url: str


_VHS = _Tool(
    name="vhs",
    label="VHS",
    repo="charmbracelet/vhs",
    asset_re=re.compile(r"vhs_(?P<version>\d+\.\d+\.\d+)_Linux_x86_64\.tar\.gz"),
    version_args=("--version",),
    version_re=re.compile(r"(\d+\.\d+\.\d+)"),
    bin_subdir="",
    install_url="https://github.com/charmbracelet/vhs#installation",
)

_FFMPEG = _Tool(
    name="ffmpeg",
    label="ffmpeg",
    repo="FFmpeg-Builds/FFmpeg-Builds",
    # Static GPL build of a release branch, for example
    # ffmpeg-n8.1.4-3-gdda796fddf-linux64-gpl-8.1.tar.xz.
    # GPL builds include libx264, which VHS needs for MP4.
    asset_re=re.compile(
        r"ffmpeg-n(?P<version>\d+(?:\.\d+)*)(?:-\d+-g[0-9a-f]+)?"
        r"-linux64-gpl-[\d.]+\.tar\.xz"
    ),
    version_args=("-version",),
    version_re=re.compile(r"version n?(\d+(?:\.\d+)+)"),
    bin_subdir="bin",
    install_url="https://ffmpeg.org/download.html",
)


def _check_version(
    tool: _Tool, spec: _VersionSpec, bin_path: _PathLike
) -> _t.Tuple[bool, _t.Optional[str]]:
    try:
        _logger.debug("checking version of %a", bin_path)
        output = subprocess.check_output([bin_path, *tool.version_args]).decode()
    except (subprocess.SubprocessError, OSError, UnicodeDecodeError):
        _logger.debug("%s failed to print its version", bin_path, exc_info=True)
        return False, None

    match = tool.version_re.search(output)
    if not match:
        first_line = output.strip().partition("\n")[0]
        _logger.debug("%s printed invalid version %r", bin_path, first_line)
        return spec.is_any, first_line

    version = match.group(1)
    if not spec.matches(version):
        _logger.debug(
            "%s has version %s, but %s is required",
            bin_path,
            version,
            spec.describe(),
        )
        return False, version

    return True, version


def _install_hint(tool: _Tool, action: str | None) -> str:
    instructions = f"see installation instructions at {tool.install_url}"
    if action and sys.platform == "darwin":
        return f"run `brew {action} {tool.name}` to {action} it, or {instructions}"
    return instructions


def _find_system(
    tool: _Tool, spec: _VersionSpec, path: str
) -> _t.Tuple[pathlib.Path | None, str]:
    bin_path = shutil.which(tool.name, path=path)
    if not bin_path:
        return None, (
            f"{tool.label} is not installed on your system; "
            + _install_hint(tool, "install")
        )

    ok, version = _check_version(tool, spec, bin_path)
    if ok:
        return pathlib.Path(bin_path), ""
    if version is None:
        problem = f"{tool.label} at {bin_path} doesn't run"
    else:
        problem = f"you have {tool.label} {version}, but {spec.describe()} is required"
    action = None if version and spec.is_too_new(version) else "upgrade"
    return None, f"{problem}; {_install_hint(tool, action)}"


def _get_repo(api: github.Github, repo_name: str):
    return api.get_repo(repo_name)


def _get_releases(repo: github.Repository.Repository):
    return repo.get_releases()


def _find_release_asset(
    api: github.Github, tool: _Tool, spec: _VersionSpec
) -> _t.Tuple[str, github.GitReleaseAsset.GitReleaseAsset]:
    best = None
    for release in _get_releases(_get_repo(api, tool.repo)):
        if release.draft or release.prerelease:
            continue
        for asset in release.assets:
            match = tool.asset_re.fullmatch(asset.name)
            if not match or not spec.matches(match["version"]):
                continue
            version = match["version"]
            # Releases come newest first, so among equal versions the newest
            # build wins.
            if best is None or _version_tuple(version) > _version_tuple(best[0]):
                _logger.debug("found %s asset %s", tool.name, asset.name)
                best = version, asset
        if best and spec.exact:
            break

    if best is None:
        raise VhsError(f"unable to find {tool.name} release for {spec.describe()}")
    return best


def _download_asset(
    asset: github.GitReleaseAsset.GitReleaseAsset,
    dest: pathlib.Path,
    name: str,
    timeout: int,
    retry: urllib3.Retry,
    reporter: ProgressReporter,
) -> pathlib.Path:
    _logger.debug("downloading %s from %s", name, asset.browser_download_url)

    with requests.Session() as session:
        adapter = requests.adapters.HTTPAdapter(max_retries=retry)
        session.mount("https://", adapter)
        session.mount("http://", adapter)

        with session.get(
            asset.browser_download_url, stream=True, timeout=timeout
        ) as stream:
            stream.raise_for_status()

            try:
                size = int(stream.headers["content-length"])
            except (KeyError, ValueError):
                size = 0
            downloaded = 0

            reporter.progress(f"downloading {name}", downloaded, size, 0)

            start = datetime.datetime.now()

            with open(dest / asset.name, "wb") as dest_file:
                for chunk in stream.iter_content(64 * 1024):
                    dest_file.write(chunk)
                    if size:
                        # note: this does not take content-encoding into account.
                        # our contents are not encoded, though, so this is fine.
                        elapsed = (datetime.datetime.now() - start).total_seconds()
                        downloaded += len(chunk)
                        speed = downloaded / elapsed if elapsed else 0
                        reporter.progress(
                            f"downloading {name}", downloaded, size, speed
                        )

    return dest / asset.name


_TMP_PREFIX = ".tmp-"
_TMP_MAX_AGE = 24 * 60 * 60
_UNUSED_MAX_AGE = 30 * 24 * 60 * 60


def _staging_dir(cache_path: pathlib.Path):
    # Inside the cache, so that the result can be renamed into place atomically.
    return tempfile.TemporaryDirectory(dir=cache_path, prefix=_TMP_PREFIX)


def _mark_used(path: pathlib.Path):
    try:
        os.utime(path)
    except OSError:
        _logger.debug("failed to update mtime of %s", path, exc_info=True)


def _cached_version(tool: _Tool, entry: pathlib.Path) -> str | None:
    match = re.fullmatch(rf"{tool.name}-({_VERSION_RE.pattern})", entry.name)
    return match.group(1) if match else None


def _find_cached(
    cache_path: pathlib.Path, tool: _Tool, spec: _VersionSpec
) -> pathlib.Path | None:
    candidates = [
        (_version_tuple(version), entry)
        for entry in cache_path.glob(f"{tool.name}-*")
        if (version := _cached_version(tool, entry))
        and spec.matches(version)
        and (entry / tool.name).is_file()
    ]
    return max(candidates)[1] if candidates else None


def _sweep_cache(cache_path: pathlib.Path, keep: _t.Collection[pathlib.Path]):
    now = time.time()
    for entry in list(cache_path.iterdir()):
        is_tmp = entry.name.startswith(_TMP_PREFIX)
        if is_tmp:
            max_age = _TMP_MAX_AGE
        elif entry not in keep and any(
            _cached_version(tool, entry) for tool in (_VHS, _FFMPEG)
        ):
            max_age = _UNUSED_MAX_AGE
        else:
            continue

        try:
            if now - entry.stat().st_mtime < max_age:
                continue
            _logger.debug("removing %s from cache", entry)
            if is_tmp:
                shutil.rmtree(entry)
            else:
                # Rename first, so that lookups never see a half-deleted version.
                with _staging_dir(cache_path) as trash:
                    os.rename(entry, pathlib.Path(trash) / entry.name)
        except OSError:
            _logger.debug("failed to remove %s", entry, exc_info=True)


def _unpack(archive: pathlib.Path, dest: pathlib.Path) -> pathlib.Path:
    shutil.unpack_archive(archive, dest)
    name = archive.name
    for ext in (".zip", ".tar.gz", ".tar.xz"):
        name = name.removesuffix(ext)
    return dest / name if (dest / name).is_dir() else dest


def _move_into_place(src: pathlib.Path, dst: pathlib.Path):
    _logger.debug("moving %s -> %s", src, dst)
    try:
        os.rename(src, dst)
    except OSError:
        if not dst.is_dir():
            raise
        _logger.debug("%s was installed by another process", dst)


def _install(
    tool: _Tool,
    spec: _VersionSpec,
    api: github.Github,
    timeout: int,
    retry: urllib3.Retry,
    cache_path: pathlib.Path,
    reporter: ProgressReporter,
) -> pathlib.Path:
    try:
        with _staging_dir(cache_path) as tmp_dir_s:
            tmp_dir = pathlib.Path(tmp_dir_s)

            reporter.progress(f"resolving {tool.name}", 0, 0, 0)
            version, asset = _find_release_asset(api, tool, spec)
            archive = _download_asset(
                asset, tmp_dir, tool.name, timeout, retry, reporter
            )

            reporter.progress(f"processing {tool.name}", 0, 0, 0)

            _logger.debug("unpacking %s", tool.name)

            src = _unpack(archive, tmp_dir / "unpacked") / tool.bin_subdir
            binary = src / tool.name
            binary.chmod(binary.stat().st_mode | stat.S_IEXEC)

            ok, reported = _check_version(tool, spec, binary)
            if not ok:
                if reported is None:
                    raise VhsError("downloaded binary doesn't run")
                raise VhsError(
                    f"downloaded binary has version {reported}, "
                    f"but {spec.describe()} is required"
                )

            dst = cache_path / f"{tool.name}-{version}"
            _move_into_place(src, dst)
    except Exception as e:
        raise VhsError(f"{tool.name} install failed: {e}") from e

    return dst


def _find_cached_or_install(
    tool: _Tool,
    spec: _VersionSpec,
    api: github.Github,
    timeout: int,
    retry: urllib3.Retry,
    cache_path: pathlib.Path,
    reporter: ProgressReporter,
) -> pathlib.Path:
    if tool_dir := _find_cached(cache_path, tool, spec):
        _logger.debug("using cached %s at %s", tool.name, tool_dir)
        return tool_dir
    _logger.debug("downloading %s", tool.name)
    return _install(tool, spec, api, timeout, retry, cache_path, reporter)


def _prepare_cache(cache_path: _t.Optional[_PathLike]) -> pathlib.Path:
    try:
        if cache_path is None:
            cache_path = default_cache_path()
        cache_path = pathlib.Path(cache_path).expanduser().resolve()
        cache_path.mkdir(parents=True, exist_ok=True)
    except (OSError, RuntimeError) as e:
        raise VhsError(
            f"cache directory is unusable: {str(e).rstrip('.')}; "
            "set $PYTHON_VHS_CACHE_PATH or pass cache_path to use another one"
        ) from e
    _logger.debug("using vhs cache path: %s", cache_path)
    return cache_path


def _check_and_install(
    vhs_spec: _VersionSpec,
    ffmpeg_spec: _VersionSpec,
    cache_path: _t.Optional[_PathLike],
    path: str,
    install: bool,
    reporter: ProgressReporter,
    timeout: int,
    retry: urllib3.Retry,
    auth: github.Auth.Auth | None,
) -> _t.Tuple[pathlib.Path, str]:
    # Pre-installed binaries are only used as a pair, so that a downloaded VHS
    # always runs with the downloaded ffmpeg, which has every codec VHS needs.
    vhs_path, problem = _find_system(_VHS, vhs_spec, path)
    if vhs_path:
        ffmpeg_path, problem = _find_system(_FFMPEG, ffmpeg_spec, path)
        if ffmpeg_path:
            _logger.debug(
                "using pre-installed vhs at %s and ffmpeg at %s", vhs_path, ffmpeg_path
            )
            return vhs_path, path
    _logger.debug("can't use pre-installed binaries: %s", problem)

    if sys.platform != "linux" or not install or platform.architecture()[0] != "64bit":
        raise VhsError(problem)

    cache_path = _prepare_cache(cache_path)
    api = github.Github(retry=retry, timeout=timeout, auth=auth)

    vhs_dir = _find_cached_or_install(
        _VHS, vhs_spec, api, timeout, retry, cache_path, reporter
    )
    ffmpeg_dir = _find_cached_or_install(
        _FFMPEG, ffmpeg_spec, api, timeout, retry, cache_path, reporter
    )

    for tool_dir in (vhs_dir, ffmpeg_dir):
        _mark_used(tool_dir)
    _sweep_cache(cache_path, keep={vhs_dir, ffmpeg_dir})

    path = os.pathsep.join(p for p in [str(vhs_dir), str(ffmpeg_dir), path] if p)
    return vhs_dir / _VHS.name, path
