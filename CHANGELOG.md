# Changelog

## [Unreleased]

- **Breaking:** VHS 2.0.0 or newer is now required by default (`min_version` defaults to
  `2.0.0` instead of `0.5.0`).
- **Breaking:** removed `repo` parameter from `resolve`. The [SVG fork] is based on VHS
  0.x, which is no longer supported.
- ttyd is no longer downloaded: VHS 2 runs the terminal itself. If you pin VHS below
  2.0.0, install ttyd yourself.
- With VHS 2, `output_path` in `Vhs.run` replaces outputs set in the tape instead of
  adding to them.

## [1.1.2] - 2026-05-12

- Bumped dependencies.
- Hardened build and publishing process to lower risk of supply-chain attacks.

## [1.1.1] - 2026-02-01

- Removed forgotten debug print.

## [1.1.0] - 2026-01-01

- Added CLI interface: `python -m vhs ...` now resolves and invokes VHS.
- Added an option to install VHS from custom GitHub repo (to use [SVG fork]).
- Releases are no longer uploaded to test version of PyPi.

## [1.0.0-post1] - 2025-10-03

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
[svg fork]: https://github.com/agentstation/vhs/
[unreleased]: https://github.com/taminomara/python-vhs/compare/v1.1.2...HEAD
