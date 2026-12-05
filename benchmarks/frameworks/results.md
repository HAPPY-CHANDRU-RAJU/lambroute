# Framework comparison results

Python 3.13.18, Linux x86_64, Intel(R) Xeon(R) Processor @ 2.30GHz. Cold figures: median (p90) of 30 fresh interpreters. A bare interpreter uses 18.7 MB RSS.

## Basic API

| | Cold start (init + 1st request) | Init | 1st request | Peak RSS | Warm GET | Package (zipped / unzipped) | Modules |
|---|---:|---:|---:|---:|---:|---:|---:|
| lambroute | 28.5 ms (33.0) | 28.4 ms | 0.1 ms | 20.5 MB | 12 µs | 0.26 / 0.6 MB | 156 |
| Powertools | 58.9 ms (68.7) | 58.6 ms | 0.3 ms | 25.7 MB | 21 µs | 1.05 / 3.8 MB | 310 |
| FastAPI + Mangum | 177.4 ms (202.7) | 176.9 ms | 0.5 ms | 43.0 MB | 113 µs | 3.16 / 9.6 MB | 436 |

## Validated API

| | Cold start (init + 1st request) | Init | 1st request | Peak RSS | Warm GET | Warm POST | Package (zipped / unzipped) | Modules |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| lambroute | 77.8 ms (90.6) | 77.4 ms | 0.5 ms | 31.0 MB | 17 µs | 17 µs | 2.94 / 7.9 MB | 245 |
| Powertools | 139.0 ms (159.9) | 137.6 ms | 1.4 ms | 39.3 MB | 44 µs | 56 µs | 3.69 / 11.0 MB | 399 |
| FastAPI + Mangum | 177.8 ms (201.6) | 177.3 ms | 0.5 ms | 43.2 MB | 108 µs | 111 µs | 3.16 / 9.6 MB | 436 |

## Installed versions

- **lambroute_basic**: lambroute 0.1.4
- **powertools_basic**: aws-lambda-powertools 3.41.0, jmespath 1.1.0, typing-extensions 4.16.0
- **fastapi_basic**: annotated-doc 0.0.7, annotated-types 0.8.0, anyio 4.16.0, fastapi 0.165.1, idna 3.21, mangum 0.22.0, opentelemetry-api 1.46.1, pydantic 2.14.4, pydantic-core 2.50.5, starlette 1.10.0, typing-extensions 4.16.0, typing-inspection 0.4.5
- **lambroute_validated**: annotated-types 0.8.0, lambroute 0.1.4, pydantic 2.14.4, pydantic-core 2.50.5, typing-extensions 4.16.0, typing-inspection 0.4.5
- **powertools_validated**: annotated-types 0.8.0, aws-lambda-powertools 3.41.0, jmespath 1.1.0, pydantic 2.14.4, pydantic-core 2.50.5, typing-extensions 4.16.0, typing-inspection 0.4.5
- **fastapi_validated**: annotated-doc 0.0.7, annotated-types 0.8.0, anyio 4.16.0, fastapi 0.165.1, idna 3.21, mangum 0.22.0, opentelemetry-api 1.46.1, pydantic 2.14.4, pydantic-core 2.50.5, starlette 1.10.0, typing-extensions 4.16.0, typing-inspection 0.4.5
