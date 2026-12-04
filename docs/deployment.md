# Deploying to AWS Lambda

## Runtimes and architectures

| Lambda runtime | x86_64 | arm64 |
|---|---|---|
| python3.10 – python3.14 | `manylinux2014_x86_64` wheel | `manylinux2014_aarch64` wheel |

Also published: `musllinux_1_2` wheels (Alpine-based container images, x86_64 and
aarch64), macOS (Intel and Apple Silicon) and Windows x64 wheels.

lambroute ships one `abi3` wheel per platform (`cp310-abi3`), valid for every
CPython ≥ 3.10. `manylinux2014` (glibc 2.17) works on both Amazon Linux 2 and
Amazon Linux 2023 runtimes.

## Building a deployment package

Install wheels **for the Lambda target**, not your workstation:

```bash
# x86_64 function
pip install --target package --platform manylinux2014_x86_64 \
    --implementation cp --python-version 3.12 --only-binary=:all: \
    "lambroute[validation]"

# arm64 (Graviton) function
pip install --target package --platform manylinux2014_aarch64 \
    --implementation cp --python-version 3.12 --only-binary=:all: \
    "lambroute[validation]"

cp -r src/* package/ && (cd package && zip -qr ../function.zip .)
```

SAM (`sam build --use-container`), CDK `PythonFunction` and the Serverless
Framework `serverless-python-requirements` plugin build inside a matching
Lambda image and pick the right wheel automatically.

Verify after deploy: `lambroute.NATIVE_AVAILABLE` should be `True`. To make
a wrong-architecture package fail loudly at init instead of silently using the
pure-Python engine, set `LAMBROUTE_ENGINE=native` on the function.

## API Gateway configuration

* **HTTP API** (recommended): a single `$default` route or `ANY /{proxy+}`
  integration, payload format 2.0 (or 1.0 — both supported). Named stages
  (`/prod/...`) are stripped automatically.
* **REST API**: `ANY /{proxy+}` plus `ANY /` with Lambda proxy integration.
  For binary responses add the media types (or `*/*`) to *Binary Media Types*.
* **Custom domains with base-path mappings**: `API(strip_prefixes=["/v1"])`.
* **Function URLs** use the 2.0 payload and work unchanged.

## Production checklist

* Docs: keep `swagger=True` with `docs_auth=...`, or set
  `LAMBROUTE_DOCS_ENABLED=false` in production.
* Keep `LAMBROUTE_DEBUG` unset.
* Configure logging (`logging.getLogger().setLevel(logging.INFO)`); access logs
  go to `lambroute.access`, errors to `lambroute`.
* Create `app` at module level so routes are registered once per execution
  environment (cold start), not per invocation.
* Prefer explicit CORS origins over `"*"`.
