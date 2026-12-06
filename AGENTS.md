# Agent context — vhs

Python-VHS wraps [VHS](https://github.com/charmbracelet/vhs), charm's tool that
renders terminal sessions into GIFs. `vhs.resolve()` finds a VHS and ffmpeg on
`PATH` that fit the requested versions, or on Linux downloads them from GitHub
releases into a cache, and returns a `Vhs` runner. The whole package is
`src/vhs/__init__.py`; its module docstring is the Sphinx documentation
(`docs/source/index.rst` pulls it in through autodoc), so keep it in step with
the API.

## Tooling

- Python 3.15 for development (pinned in `.python-version`). The project
  supports 3.12+; the tox matrix exercises every supported version.
- Dependencies managed by `uv add` / `uv sync`, never `pip install`. Avoid hand-editing;
  if you must, pin dependencies by a major-bounded range (`>=X.Y.Z,<X+1`).
- Test orchestration: `tox` (with `tox-uv`). Envs defined in `tox.toml`: per-Python test envs (`3.12` … `3.15`),
  `lint`, `type`, `type-runtime` (`src/` against the runtime deps alone),
  plus `coverage-clean` / `coverage-combine` helpers.
- Task wrapper: `poe` — recommended convenience layer. Tasks in `poe_tasks.toml` mostly delegate to tox envs.
- Lint/pre-commit: `prek` (a pre-commit-compatible runner).
- Doctests: Sybil (`conftest.py`) runs the code blocks in docstrings and `.rst` files.

## Common commands

```sh
# Install / sync the dev environment; commit the uv.lock it writes
uv sync

# Run the hooks on every commit
uv run prek install

# Lint (ruff + standard hygiene hooks)
uv run poe lint     # or: uv run tox -e lint

# Type check (ty)
uv run poe type     # or: uv run tox -e type,type-runtime

# Tests on Python 3.15 with combined coverage
uv run poe test     # or: uv run tox -e coverage-clean,3.15,coverage-combine

# Full Python matrix + lint + type + coverage combine
uv run poe test-all # or: uv run tox p

# Extra args go to pytest
uv run poe test -k test_system_vhs -v
uv run poe test-all -x --lf

# Docs (Sphinx, nitpicky)
uv run poe doc
uv run poe doc-watch
```

Extra args to poe `test` / `test-all` reach pytest through `PYTEST_ADDOPTS`. With
tox, pass them as posargs: `uv run tox -e 3.15 -- -k test_system_vhs`.

Tests that download VHS or ffmpeg call the GitHub API, which rate-limits
anonymous clients: set `GITHUB_TOKEN` (tox passes it through).

Gotcha: prek skips untracked files. Track them first using `git add -N`.

## Configs and references

- `.github/workflows/ci.yaml`: lint, type and test on every PR; a `v*` tag
  publishes to PyPI and creates the GitHub release;
- `.pre-commit-config.yaml`: prek/linting config;
- `.cl-keeper.yaml`: cl-keeper config for `CHANGELOG.md`;
- `.readthedocs.yaml`: Read the Docs build;
- `poe_tasks.toml`: shortcuts for saving time;
- `pyproject.toml`: main python config;
- `pytest.toml`: pytest options; pytest ignores `[tool.pytest]` in `pyproject.toml`;
- `renovate.json`: renovate config — add custom matchers and policies here,
  ensure all dependencies self-update;
- `ruff.base.toml`: the team's ruff policy, copied from python-template —
  don't edit it, add project rules to `[tool.ruff.lint]` in `pyproject.toml`;
- `tox.toml`: main testing entry point;
- `README.md`: documentation for users of this project;
- `CONTRIBUTING.md`: documentation for maintainers of this project.

## Releases

`uv run poe release <version|auto|major|minor|patch>` (cl-keeper) turns the
`## [Unreleased]` section of `CHANGELOG.md` into a release, commits it and
creates the `vX.Y.Z` tag. Pushing
the tag runs CI, which publishes to PyPI and creates the GitHub release with the
changelog text. `CONTRIBUTING.md` has the procedure.

`setuptools_scm` sources the version from git tags into the distribution
metadata. `vhs.__version__` reads it back with `importlib.metadata`; the working
tree carries no version literal and no generated version module.

## Conventions worth knowing

- All public symbols should be listed in `__all__`; the `test_public_exports.py` test
  enforces this. Modules that start with underscore are exempt from this check.
- User-visible changes go under `## [Unreleased]` in `CHANGELOG.md`; the `clk`
  hook checks its format.
- Don't bypass pre-commit hooks (`--no-verify`, etc.) — CI runs the same
  `prek` config, so anything you skip locally fails there.
- SDD-related documents (superpowers, gsd, han) live in
  `docs/plans/{feature-name}/{spec|plan|...}.md`.
