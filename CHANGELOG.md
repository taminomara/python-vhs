# Changelog

## [Unreleased]

## [2.0.0] - 2026-12-06

### Breaking

- VHS 2.x is now required (at least 2.0.0 and below 3.0.0).
- pre-installed VHS is only used together with pre-installed ffmpeg, if both fit their
  version requirements. Otherwise, on Linux, both are downloaded.
- removed `repo` parameter from `resolve`. The [SVG fork] is based on VHS 0.x, which is no
  longer supported.
- default cache directory moved from the system temp directory to
  `$XDG_CACHE_HOME/python-vhs` (`~/.cache/python-vhs` by default).

### Added

- Added `version`, `ffmpeg_version`, `ffmpeg_min_version` and `ffmpeg_max_version`
  parameters to `resolve`.

### Changed

- ttyd is no longer downloaded: VHS 2 runs the terminal itself. If you pin VHS below
  2.0.0, install ttyd yourself.
- With VHS 2, `output_path` in `Vhs.run` replaces outputs set in the tape instead of
  adding to them.
- Cache keeps each VHS and ffmpeg version in its own directory. `resolve` uses the newest
  cached versions that fit before downloading new ones. Caches made by earlier versions of
  Python-VHS are not reused. VHS and FFMpeg versions that weren't used for more than 30
  days are cleaned up automatically.
- Downloads are unpacked inside the cache directory and moved into place atomically. This
  fixes "Invalid cross-device link" errors when the cache and the system temp directory
  are on different filesystems.
- `resolve` only looks for the cache directory when it needs to download or use cached
  binaries.
- `resolve` authenticates GitHub API requests with `$GITHUB_TOKEN` if it's set and `auth`
  is not given.
- Added Python 3.15 support.

### Removed

- Removed `vhs.version_tuple`, `vhs.__version_tuple__`, `vhs.commit_id` and
  `vhs.__commit_id__`. `vhs.__version__` and `vhs.version` remain.

### Fixed

- Fixed error message for `min_version` not being less than `max_version`.
- Fixed downloads ignoring the `retry` policy.
- Fixed `resolve` raising `OSError` instead of `VhsError` when the cache directory can't
  be created.
- `default_cache_path` is now in `vhs.__all__`.

## [1.1.2] - 2026-05-12

### Changed

- Bumped dependencies.
- Hardened build and publishing process to lower risk of supply-chain attacks.

## [1.1.1] - 2026-02-01

### Fixed

- Removed forgotten debug print.

## [1.1.0] - 2026-01-01

### Added

- Added CLI interface: `python -m vhs ...` now resolves and invokes VHS.
- Added an option to install VHS from custom GitHub repo (to use [SVG fork]).

### Removed

- Releases are no longer uploaded to test version of PyPi.

## [1.0.0-post1] - 2025-10-03

### Changed

- Moved documentation to Read the Docs and updated all links.

## [1.0.0] - 2025-09-30

- Initial release.

## [1.0.0-beta0] - 2025-09-30

- Pre-release.

- Added `max_version` parameter.

- Added `auth` parameter to pass GitHug auth token.

- Small bug fixes.

- Updated CI and dependencies.

[1.0.0]: https://github.com/taminomara/python-vhs/compare/v1.0.0-beta0...v1.0.0
[1.0.0-beta0]: https://github.com/taminomara/python-vhs/releases/tag/v1.0.0-beta0
[1.0.0-post1]: https://github.com/taminomara/python-vhs/compare/v1.0.0...v1.0.0-post1
[1.1.0]: https://github.com/taminomara/python-vhs/compare/v1.0.0-post1...v1.1.0
[1.1.1]: https://github.com/taminomara/python-vhs/compare/v1.1.0...v1.1.1
[1.1.2]: https://github.com/taminomara/python-vhs/compare/v1.1.1...v1.1.2
[2.0.0]: https://github.com/taminomara/python-vhs/compare/v1.1.2...v2.0.0
[svg fork]: https://github.com/agentstation/vhs/
[unreleased]: https://github.com/taminomara/python-vhs/compare/v2.0.0...HEAD
