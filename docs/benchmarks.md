# Benchmarks

For a comparison with Powertools for AWS Lambda and FastAPI + Mangum (cold start,
memory, warm latency, package size), see
[benchmarks/frameworks](../benchmarks/frameworks/README.md).

Reproduce: `python tests/benchmarks/bench_routing.py --json results.json`.
Both engines run identical workloads in the same process; each figure is the
median of 7 repeats. Raw results: [benchmark-results.json](benchmark-results.json).

Environment: CPython 3.13, Linux x86_64, release build (LTO, `codegen-units=1`).
Numbers are µs per operation (lower is better).

## Route matching (engine only, includes the Python→Rust call)

Route table: half static (`/svcN/status`), half dynamic
(`/svcN/items/{item_id}/parts/{part_id}`); lookups target the last route registered.

| Routes | Match | pure Python | Rust | Speed-up |
|---:|---|---:|---:|---:|
| 10 | static | 0.69 | 0.15 | 4.5× |
| 10 | dynamic (2 params) | 1.19 | 0.40 | 3.0× |
| 10 | not found | 0.60 | 0.11 | 5.3× |
| 100 | static | 0.75 | 0.14 | 5.2× |
| 100 | dynamic | 1.26 | 0.41 | 3.1× |
| 1,000 | static | 0.73 | 0.15 | 4.8× |
| 1,000 | dynamic | 1.21 | 0.45 | 2.7× |
| 10,000 | static | 0.70 | 0.16 | 4.5× |
| 10,000 | dynamic | 1.16 | 0.42 | 2.8× |
| 10,000 | not found | 0.59 | 0.12 | 5.2× |

Registration: 0.7–0.9 µs/route (Rust) vs 2.5–3.3 µs/route (Python), i.e.
~9 ms vs ~33 ms for 10,000 routes.

Both engines are segment tries, so lookup cost depends on path depth, not
route count. Dynamic matches cost more in Rust than static ones mostly because
of building the Python `dict` of parameters at the boundary.

## End to end (`app.resolve(event)`)

HTTP API v2 event → adapter → routing → query/path binding with coercion →
handler → JSON serialization → Lambda response dict.

| Routes | pure Python | Rust | Speed-up |
|---:|---:|---:|---:|
| 10 | 10.3 | 9.1 | 1.13× |
| 1,000 | 10.7 | 9.0 | 1.19× |

**Interpretation:** routing is ~1 µs of a ~10 µs framework pipeline, so the
Rust engine saves ~1–1.5 µs per request. Both are negligible next to Lambda
invocation overhead and any I/O. Following the PRD's performance principle,
nothing else was moved to Rust: request parsing, binding and JSON
serialization operate on Python objects, and the conversion cost would exceed
the gain.

## Cold start

`import lambroute; API()` in a fresh interpreter: **≈35 ms** with either
engine (was ≈73 ms before making `asyncio` and `importlib.metadata` lazy/static).
Most of the remainder is standard-library modules (`logging`, `inspect`, `re`,
`dataclasses`) that the Lambda Python runtime bootstrap already imports, so
the incremental cost inside Lambda is lower. The native extension itself
loads in well under 1 ms. Pydantic is only imported when a route uses it.
