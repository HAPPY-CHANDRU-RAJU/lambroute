# Framework comparison: lambroute vs Powertools vs FastAPI + Mangum

The same small API is written three ways in [`apps/`](apps), in two variants:

- **basic**: `GET /items/{item_id}?limit=` with typed path/query parameters, no Pydantic.
- **validated**: the GET plus `POST /items` with a Pydantic body model, response model,
  422 on invalid input, and Swagger UI enabled.

Every app is checked for correct behaviour (200 with the right body, 201 on create,
422 on a bad body) before it is timed.

```bash
python benchmarks/frameworks/run.py            # needs uv; ~5 minutes
python benchmarks/frameworks/chart.py          # redraws cold-start.png
```

Results: [results.md](results.md) · [results.json](results.json) · chart: `cold-start.png`.

## What is measured

| Metric | How |
|---|---|
| Cold start | In a **fresh interpreter**: import the app module (framework import + app setup) plus the first request. Median and p90 of 30 runs, interleaved across frameworks. |
| Peak RSS | `ru_maxrss` of that process after the first request (a bare interpreter is ~19 MB). |
| Warm latency | `handler(event, context)` per request after warm-up, median of 7 × 2,000 calls, with an API Gateway HTTP API v2 event. |
| Package size | `uv pip install --target` of the app's requirements, zipped like a Lambda deployment (no `__pycache__`, no `.dist-info`). |

## Fairness rules

- Each framework gets its own virtual environment and its recommended setup:
  Powertools uses `APIGatewayHttpResolver` (`enable_validation=True` + `enable_swagger()`
  in the validated app); FastAPI uses **`async def`** endpoints (plain `def` runs in a
  thread pool and was ~5× slower per request under Mangum); Mangum runs with
  `lifespan="off"`.
- All validated apps depend on the same `pydantic` and nothing else extra.
- Bytecode is precompiled for all apps, and the first run of each app is discarded.

## Limits — read before quoting numbers

- These are **framework** costs measured on a general-purpose Linux VM, not inside AWS
  Lambda. A real cold start also includes downloading the package and starting the
  Lambda runtime, which is the same for every framework, so total cold-start savings in
  Lambda are smaller in relative terms. Lambda functions with little memory get a
  fraction of a vCPU, so absolute init times there are usually higher.
- Absolute milliseconds varied by up to 14% between two runs on this machine; the
  **ratios** between frameworks moved by less than 2%. Quote ratios, and re-run on your own
  hardware.
- Powertools can be attached as an AWS-managed Lambda layer, in which case it does not
  count toward your deployment package size.
- Warm-request differences are microseconds; in most real APIs, database and network
  calls dominate.
