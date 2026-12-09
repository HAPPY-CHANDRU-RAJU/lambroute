# Changelog

All notable changes to this project are documented here. The project follows
[Semantic Versioning](https://semver.org/) and the
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format.

## [Unreleased]

## [0.1.5] - 2026-12-09

### Added
- `benchmarks/frameworks/`: a reproducible cold-start, memory, latency and package-size
  comparison with Powertools for AWS Lambda and FastAPI + Mangum.
- `SECURITY.md` (private vulnerability reporting), `CONTRIBUTING.md`, Code of Conduct,
  issue and pull request templates.

### Changed
- README: added the Powertools / FastAPI + Mangum comparison to the Performance section.
- Release re-runs no longer try to modify an already-published GitHub release, so the
  pipeline works with GitHub's immutable releases.
- Dependabot waits 7 days before proposing new versions (supply-chain cooldown).
- `make check` now runs exactly the CI checks, including the Rust ones.
- `.github/rulesets/main-protection.json` now matches the live ruleset exactly, including
  required checks accepted only from GitHub Actions.

## [0.1.4] - 2026-12-04

### Changed
- Release pipeline rebuilt (see `docs/release-process.md`): every merge to `main` with a new
  version is built for 7 platforms, smoke-tested on each, approved, published to PyPI with
  attestations, tagged and released on GitHub, then verified by installing from PyPI.
  Releases are idempotent and resumable; newer merges supersede in-flight runs; actions are
  pinned to commit SHAs; jobs run with least privilege. PRs show what merging will release.
- Dependabot updates reduced to a monthly grouped PR for GitHub Actions and Cargo.

### Fixed
- Flaky logging-middleware test: it asserted a short token was absent from a log line that
  contains a random request id, which could contain that token by chance.

## [0.1.3] - 2026-12-04

### Changed
- Faster release builds: native Linux arm64 runners, parallel test and build jobs, sccache and
  Rust build caching. Windows arm64 wheels are no longer built.

## [0.1.2] - 2026-12-04

### Added
- Wheels for musllinux (Alpine) on x86_64 and aarch64.

## [0.1.1] - 2026-12-04

### Added
- PyPI project links for the architecture, deployment, benchmarks and examples docs.
- Release pipeline (tag, GitHub release, PyPI publish) and pull-request CI
  (ruff, mypy, pylint, pytest).
- Makefile with `lint`, `test`, `check`, `build` and `clean` targets.

### Fixed
- Project URLs now point at the correct GitHub repository.
- mypy `override` error on `_MultiDict.get` across mypy versions.

## [0.1.0] - 2026-12-03

### Added
- `API` application with decorator routing (`get/post/put/patch/delete/options/head`),
  modular `Router`s with prefixes, tags and auth, and `include_router`.
- Rust routing engine (PyO3, abi3) with static/dynamic/greedy segments, backtracking,
  404/405 detection, HEAD→GET, duplicate and conflicting-parameter detection.
- Pure-Python reference engine with identical behaviour; `LAMBROUTE_ENGINE` selection.
- Adapters for API Gateway REST API, HTTP API payload 1.0 and 2.0 (and Function URLs),
  stage stripping, `strip_prefixes`, base64 bodies, cookies, multi-value query/headers.
- Signature-based parameter binding with built-in coercion; optional Pydantic v2 body,
  parameter and response-model validation.
- Response serialization strategy, custom envelopes, binary responses, tuples.
- Centralized exception handling, safe 500s, `debug` mode, custom error formatter.
- Middleware pipeline, `RequestLoggingMiddleware`, `SecurityHeadersMiddleware`.
- `APIKeyAuth`, `BearerAuth`, custom auth providers, per-route `authorize`.
- `CORSConfig` with automatic preflight.
- OpenAPI 3.1 generation, Swagger UI, ReDoc, protected or disabled docs.
- Async handlers on a reused per-environment event loop.
- `lambroute.testing`: event builders and `TestClient`.

[Unreleased]: https://github.com/HAPPY-CHANDRU-RAJU/lambroute/compare/v0.1.4...HEAD
[0.1.4]: https://github.com/HAPPY-CHANDRU-RAJU/lambroute/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/HAPPY-CHANDRU-RAJU/lambroute/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/HAPPY-CHANDRU-RAJU/lambroute/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/HAPPY-CHANDRU-RAJU/lambroute/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/HAPPY-CHANDRU-RAJU/lambroute/releases/tag/v0.1.0
