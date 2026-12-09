# lambroute

[![PyPI](https://img.shields.io/pypi/v/lambroute.svg)](https://pypi.org/project/lambroute/)
[![Python versions](https://img.shields.io/pypi/pyversions/lambroute.svg)](https://pypi.org/project/lambroute/)
[![CI](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/actions/workflows/ci.yml/badge.svg?event=pull_request)](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/actions/workflows/ci.yml)
[![Release](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/actions/workflows/release.yml/badge.svg?branch=main)](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Lambda + Route + Swagger.** A lightweight Python API framework for AWS Lambda,
with a Rust routing core and auto-generated OpenAPI/Swagger docs.

Write plain Python functions; lambroute handles routing, parameter parsing,
validation, responses, errors, CORS, auth hooks and OpenAPI/Swagger for
API Gateway (REST API, HTTP API 1.0 / 2.0) and Lambda Function URLs.

```bash
pip install lambroute                 # core: zero runtime dependencies
pip install "lambroute[validation]"   # + Pydantic v2 request/response models
```

Supported: CPython 3.10–3.14 on Linux x86_64 / arm64 (glibc: AWS Lambda; musl: Alpine),
macOS (Intel and Apple Silicon) and Windows x64. One `abi3` wheel per platform covers every
supported Python version; other platforms build from the source distribution (needs Rust).

## Quick start

```python
from lambroute import API

app = API(title="Customer Management API", version="1.0.0", swagger=True)

@app.get("/customers")
def get_customers(limit: int = 20):
    return {"success": True, "data": []}

@app.get("/customers/{customer_id}")
def get_customer(customer_id: str):
    return {"customer_id": customer_id}

@app.post("/customers", status_code=201)
def create_customer(request):            # `request` (or `r: Request`) injects the Request
    return {"received": request.json()}

def lambda_handler(event, context):
    return app.resolve(event, context)   # or simply: lambda_handler = app
```

`GET /docs` serves Swagger UI, `/redoc` ReDoc, and `/openapi.json` the spec — all
generated from the same route registry used for routing.

## Features

| Area | What you get |
|---|---|
| Routing | `@app.get/post/put/patch/delete/options/head`, `{param}` and greedy `{proxy+}` paths, static-over-dynamic priority with backtracking, `Router(prefix=…)` modules (nestable), duplicate/conflict detection at import time, 404 / 405 + `Allow`, HEAD→GET, configurable trailing slashes, `strip_prefixes` and automatic stage stripping |
| Parameters | Bound from the signature: path, query (`list[int]` for repeated keys), headers (`Header()`), body (Pydantic model or `Body()`), `Request` injection, `Annotated[..., Query(alias=…), Ge(1)]` |
| Validation | Built-in coercion for `str/int/float/bool/Decimal/UUID/date/datetime/Enum/Literal/Optional/list` (no Pydantic needed); Pydantic v2 models, constraints and `response_model` when installed. All errors are collected into one 422 |
| Responses | dict/list/scalars → JSON, `str` → text, `bytes` → base64 binary, `None` → 204, `(body, status[, headers])` tuples, `Response`/`JSONResponse`, cookies, pluggable `ResponseSerializer` / envelope |
| Errors | `HTTPException` hierarchy, `@app.exception_handler(...)`, uniform JSON error body with `request_id`, no stack traces or exception messages leaked (opt-in `debug`), pluggable `error_formatter` |
| Middleware | `(request, call_next) -> Response`, deterministic order, `RequestLoggingMiddleware` (structured, never logs bodies), `SecurityHeadersMiddleware` |
| Auth | `APIKeyAuth` (constant-time), `BearerAuth(verifier)` (bring PyJWT or anything), custom providers, app/router/route level, `public=True`, `authorize=` → 403 |
| CORS | `CORSConfig` with exact/regex origins, credentials safety check, automatic preflight |
| Async | `async def` handlers on a reused per-environment event loop |
| Testing | `lambroute.testing.TestClient` + event builders for all three payload formats |

## Validation example

```python
from pydantic import BaseModel, EmailStr
from lambroute import API

app = API(swagger=True)

class EmployeeCreate(BaseModel):
    name: str
    email: EmailStr
    department: str

@app.post("/employees", request_model=EmployeeCreate, status_code=201)
def create_employee(body: EmployeeCreate):
    return {"name": body.name, "email": body.email}
```

Invalid input yields:

```json
{"error": {"code": "validation_error", "message": "Request validation failed",
  "details": [{"loc": ["body", "email"], "msg": "value is not a valid email address: ...", "type": "value_error"}],
  "request_id": "c6af9ac6-..."}}
```

## Modular routers, auth and CORS

```python
from lambroute import API, APIKeyAuth, BearerAuth, CORSConfig, Router

app = API(
    auth=BearerAuth(lambda token, request: verify_jwt(token)),   # default for all routes
    cors=CORSConfig(allow_origins=["https://app.example.com"]),
    swagger=True,
    docs_auth=APIKeyAuth(keys=["docs-secret"]),                 # protect /docs in prod
)

customers = Router(prefix="/customers", tags=["customers"])

@customers.get("/{customer_id}", authorize=lambda r: "read" in r.principal["scopes"])
def get_customer(customer_id: int):
    ...

@app.get("/health", public=True)
def health():
    return "ok"

app.include_router(customers)
```

## Testing without AWS

```python
from lambroute.testing import TestClient

client = TestClient(app)                          # HTTP API v2 events
assert client.get("/customers/1", headers={"Authorization": "Bearer t"}).status_code == 200
TestClient(app, event_format="rest")              # REST API proxy events
TestClient(app, event_format="http-v1")           # HTTP API payload 1.0
```

## Configuration (environment)

| Variable | Default | Effect |
|---|---|---|
| `LAMBROUTE_DEBUG` | `false` | Adds exception type/message (never tracebacks) to 500 bodies |
| `LAMBROUTE_DOCS_ENABLED` | `true` | `false` turns docs off even if `swagger=True` |
| `LAMBROUTE_ENGINE` | `auto` | `native` (require Rust), `python` (force fallback) |

## Performance

Routing runs in a Rust trie (PyO3) with exactly one Python→Rust call per
request. On x86_64 / Python 3.13 it matches routes 3–5× faster than the
identical pure-Python engine, flat from 10 to 10,000 routes (~0.15 µs static,
~0.4 µs dynamic). Because routing is a small part of a request, the full
event→response pipeline is ~1.1–1.2× faster (≈9 µs vs ≈10 µs). Import plus
`API()` is ≈35 ms with either engine. Full method and numbers:
[docs/benchmarks.md](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/blob/main/docs/benchmarks.md).

Against other Lambda frameworks (same API, Python 3.13, median of 30 fresh
interpreters), basic API:

| | Cold start | Peak RSS | Warm GET | Package (zipped) |
|---|---:|---:|---:|---:|
| lambroute | 28.5 ms | 20.5 MB | 12 µs | 0.26 MB |
| Powertools | 58.9 ms | 25.7 MB | 21 µs | 1.05 MB |
| FastAPI + Mangum | 177.4 ms | 43.0 MB | 113 µs | 3.16 MB |

With Pydantic validation and Swagger the gap narrows but holds (cold start
78 ms vs 139 ms vs 178 ms). Method, validated-API numbers and a script to
re-run them: [benchmarks/frameworks](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/tree/main/benchmarks/frameworks).

If no native wheel is available, lambroute falls back to the pure-Python
engine (identical behaviour, verified by a randomized parity test) and logs a
warning; set `LAMBROUTE_ENGINE=native` to fail fast instead.

## Documentation

- [Architecture & request lifecycle](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/blob/main/docs/architecture.md)
- [Deploying to AWS Lambda](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/blob/main/docs/deployment.md)
- [Benchmarks](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/blob/main/docs/benchmarks.md)
- [Examples](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/tree/main/examples)
- [Changelog](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/blob/main/CHANGELOG.md)

## Development

```bash
python -m venv .venv && . .venv/bin/activate
make install   # editable install + dev tools (builds the Rust extension)
make check     # everything CI runs
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the workflow and
[docs/release-process.md](docs/release-process.md) for how releases are published.

## Security

Please report vulnerabilities privately; see [SECURITY.md](SECURITY.md). Every release
is built and published by CI with signed provenance (PyPI attestations, GitHub
build-provenance attestations and `SHA256SUMS`).

## License

MIT
