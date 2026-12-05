"""Measure one app in a fresh interpreter. Run by run.py; prints one JSON line.

Usage: python measure.py <app_module> <cold|warm>

Only `time`, `sys` and `importlib` are imported before the clock starts, so
everything the framework needs is counted in its own init time.
"""

import importlib
import sys
import time

T0 = time.perf_counter()
APP = importlib.import_module(sys.argv[1])
T1 = time.perf_counter()


def _event(method, path, query="", body=None, params=None):
    """API Gateway HTTP API (payload 2.0) event, as Lambda delivers it."""
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": query,
        "cookies": [],
        "headers": {
            "content-type": "application/json",
            "host": "abc123.execute-api.us-east-1.amazonaws.com",
            "user-agent": "bench",
            "x-forwarded-proto": "https",
            "x-forwarded-port": "443",
            "x-forwarded-for": "203.0.113.1",
        },
        "queryStringParameters": params,
        "requestContext": {
            "accountId": "123456789012",
            "apiId": "abc123",
            "domainName": "abc123.execute-api.us-east-1.amazonaws.com",
            "domainPrefix": "abc123",
            "http": {
                "method": method,
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": "203.0.113.1",
                "userAgent": "bench",
            },
            "requestId": "req-1",
            "routeKey": "$default",
            "stage": "$default",
            "time": "05/Dec/2026:10:00:00 +0000",
            "timeEpoch": 1796464800000,
        },
        "body": body,
        "isBase64Encoded": False,
    }


class Context:
    """Minimal stand-in for the Lambda context object."""

    function_name = "bench"
    function_version = "$LATEST"
    invoked_function_arn = "arn:aws:lambda:us-east-1:123456789012:function:bench"
    memory_limit_in_mb = 512
    aws_request_id = "req-1"
    log_group_name = "/aws/lambda/bench"
    log_stream_name = "stream"

    @staticmethod
    def get_remaining_time_in_millis():
        return 30_000


GET = _event("GET", "/items/42", "limit=5", params={"limit": "5"})
POST = _event("POST", "/items", body='{"name": "widget", "price": 9.5, "tags": ["a"]}')
BAD_POST = _event("POST", "/items", body='{"name": "widget", "price": "not-a-number"}')
CTX = Context()
VALIDATED = sys.argv[1].endswith("_validated")

T2 = time.perf_counter()
first = APP.handler(GET, CTX)
T3 = time.perf_counter()

# Everything below runs after the clock-sensitive part.
import copy  # noqa: E402
import json  # noqa: E402
import resource  # noqa: E402
import statistics  # noqa: E402


def _check(resp, status):
    assert resp["statusCode"] == status, (sys.argv[1], resp)
    return json.loads(resp["body"]) if resp.get("body") else None


body = _check(first, 200)
assert body["id"] == 42, body
if VALIDATED:
    created = _check(APP.handler(copy.deepcopy(POST), CTX), 201)
    assert created == {"id": 1, "name": "widget", "price": 9.5, "tags": ["a"]}, created
    _check(APP.handler(copy.deepcopy(BAD_POST), CTX), 422)

result = {
    "app": sys.argv[1],
    "init_ms": (T1 - T0) * 1000,
    "first_request_ms": (T3 - T2) * 1000,
    "cold_total_ms": (T1 - T0 + T3 - T2) * 1000,
    "max_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
    "modules_loaded": len(sys.modules),
}

if sys.argv[2] == "warm":

    def per_request_us(event, n=2000, repeats=7):
        samples = []
        for _ in range(repeats):
            batch = [copy.deepcopy(event) for _ in range(n)]
            start = time.perf_counter()
            for ev in batch:
                APP.handler(ev, CTX)
            samples.append((time.perf_counter() - start) / n * 1e6)
        return statistics.median(samples)

    per_request_us(GET, n=500, repeats=2)  # warm-up
    result["warm_get_us"] = per_request_us(GET)
    if VALIDATED:
        result["warm_post_us"] = per_request_us(POST)

print(json.dumps(result))
