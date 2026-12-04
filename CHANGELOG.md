# Changelog

All notable changes to this project are documented here. The project follows
[Semantic Versioning](https://semver.org/) and the
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format.

## [Unreleased]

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

[Unreleased]: https://github.com/lambroute/lambroute/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/lambroute/lambroute/releases/tag/v0.1.0
