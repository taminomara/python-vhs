# Contributing to Python VHS

## Development

This repo uses [`uv`](https://docs.astral.sh/uv/) for dependency management,
[`tox`](https://tox.wiki/) (via `tox-uv`) for the test matrix, and
[`prek`](https://github.com/j178/prek) (a pre-commit-compatible runner) for
linting. [`poe`](https://poethepoet.natn.io/) is an optional task wrapper.
Install `uv` first, then:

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

# Full matrix, then serve the HTML coverage report on localhost:8081
uv run poe cov-report
```

Extra args to poe `test` / `test-all` reach pytest through `PYTEST_ADDOPTS`. With
tox, pass them as posargs: `uv run tox -e 3.15 -- -k test_system_vhs`.

Tests that download VHS or ffmpeg call the GitHub API, which rate-limits
anonymous clients. Set `GITHUB_TOKEN` to a token of yours to lift the limit.

Gotcha: prek skips untracked files. Track them first using `git add -N`.

## Docs

```sh
uv run poe doc        # Build HTML into docs/build/html.
uv run poe doc-watch  # Run sphinx-autobuild.
```

## Release process

1. Make sure `## [Unreleased]` in `CHANGELOG.md` lists every change.
2. Run `uv run poe release` with the version (`1.2.0`) or the part to bump
   (`auto`, `major`, `minor`, `patch`; add `--rc` and the like for a
   pre-release). cl-keeper turns the unreleased section into a release, then
   pauses for review before it commits it and creates the `vX.Y.Z` tag.
3. Push the commit and the tag: `git push --follow-tags`.

The tag's CI run tests the package, publishes it to PyPI and creates the GitHub
release with the changelog text.
