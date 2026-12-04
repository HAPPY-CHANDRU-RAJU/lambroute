"""Middleware, CORS, custom errors and structured logging."""

import logging
import time

from lambroute import (
    API,
    CORSConfig,
    JSONResponse,
    RequestLoggingMiddleware,
    SecurityHeadersMiddleware,
)

logging.getLogger().setLevel(logging.INFO)

app = API(
    title="Middleware demo",
    cors=CORSConfig(allow_origins=["https://app.example.com"], allow_credentials=True),
)
app.add_middleware(RequestLoggingMiddleware())  # outermost: logs final status
app.add_middleware(SecurityHeadersMiddleware())


@app.middleware
def timing(request, call_next):
    start = time.perf_counter()
    response = call_next(request)
    response.set_header("Server-Timing", f"app;dur={(time.perf_counter() - start) * 1000:.2f}")
    return response


class QuotaExceeded(Exception):
    pass


@app.exception_handler(QuotaExceeded)
def quota(request, exc):
    return JSONResponse({"error": {"code": "quota_exceeded"}}, 429, {"Retry-After": "60"})


@app.get("/reports/{report_id}")
async def get_report(report_id: str):
    if report_id == "big":
        raise QuotaExceeded()
    return {"id": report_id}


lambda_handler = app
