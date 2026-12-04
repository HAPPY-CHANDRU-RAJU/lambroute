"""Middleware pipeline (Chain of Responsibility).

A middleware is any callable ``(request, call_next) -> Response``::

    def timing(request, call_next):
        start = time.perf_counter()
        response = call_next(request)
        response.set_header("X-Elapsed-Ms", f"{(time.perf_counter() - start) * 1000:.1f}")
        return response

    app.add_middleware(timing)

Lifecycle and ordering
----------------------
* Middleware run in registration order: the first added is the outermost
  (sees the request first and the response last).
* Route matching happens *before* the chain, so ``request.route`` and
  ``request.path_params`` are available (``request.route`` is ``None`` for
  404/405 responses).
* Authentication, validation and the handler run at the innermost level.
  Exceptions raised there are converted to responses by the exception
  handlers *before* returning through the chain, so middleware always see
  a :class:`Response` (including 4xx/5xx) and never a handler exception.
* An exception raised by a middleware itself propagates outward to the
  application's exception boundary and is rendered there; outer middleware
  are skipped for that request.
* CORS preflight requests are answered before the chain.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Sequence
from typing import Any, Protocol

from .request import Request
from .response import JSONResponse, Response

__all__ = [
    "CallNext",
    "Middleware",
    "MiddlewareStack",
    "RequestLoggingMiddleware",
    "SecurityHeadersMiddleware",
]

CallNext = Callable[[Request], Response]


class Middleware(Protocol):
    def __call__(self, request: Request, call_next: CallNext) -> Response: ...


class MiddlewareStack:
    """Holds middleware and builds the call chain once (cached until changed)."""

    __slots__ = ("_built", "_endpoint", "_middleware")

    def __init__(self) -> None:
        self._middleware: list[Middleware] = []
        self._built: CallNext | None = None
        self._endpoint: CallNext | None = None

    def add(self, middleware: Middleware) -> None:
        if not callable(middleware):
            raise TypeError("middleware must be callable as (request, call_next) -> Response")
        self._middleware.append(middleware)
        self._built = None

    def __len__(self) -> int:
        return len(self._middleware)

    @property
    def middleware(self) -> tuple[Middleware, ...]:
        return tuple(self._middleware)

    def build(self, endpoint: CallNext) -> CallNext:
        if self._built is not None and self._endpoint is endpoint:
            return self._built
        chain = endpoint
        for mw in reversed(self._middleware):
            chain = _link(mw, chain)
        self._built, self._endpoint = chain, endpoint
        return chain


def _link(mw: Middleware, nxt: CallNext) -> CallNext:
    def call(request: Request) -> Response:
        result: Any = mw(request, nxt)
        return result if isinstance(result, Response) else JSONResponse(result)

    return call


class RequestLoggingMiddleware:
    """Emits one structured (JSON) log line per request.

    Logged fields: method, route template, path, status, duration_ms,
    request_id, source_ip (optional). Bodies, query strings and headers are
    never logged, so credentials and PII stay out of logs by default.

    Args:
        logger: Target logger (default ``lambroute.access``).
        level: Log level for successful requests; 5xx are logged at ERROR.
        include_source_ip: Include the client IP (off by default: it is PII in many regimes).
        add_request_id_header: Echo the request id as ``X-Request-Id``.
    """

    def __init__(
        self,
        logger: logging.Logger | None = None,
        *,
        level: int = logging.INFO,
        include_source_ip: bool = False,
        add_request_id_header: bool = True,
    ) -> None:
        self.logger = logger or logging.getLogger("lambroute.access")
        self.level = level
        self.include_source_ip = include_source_ip
        self.add_request_id_header = add_request_id_header

    def __call__(self, request: Request, call_next: CallNext) -> Response:
        start = time.perf_counter()
        status = 500
        try:
            response = call_next(request)
            status = response.status_code
            if self.add_request_id_header and request.request_id:
                response.headers.setdefault("X-Request-Id", request.request_id)
            return response
        finally:
            record: dict[str, Any] = {
                "event": "request",
                "method": request.method,
                "route": request.route.path if request.route else None,
                "path": request.path,
                "status": status,
                "duration_ms": round((time.perf_counter() - start) * 1000, 3),
                "request_id": request.request_id,
            }
            if self.include_source_ip:
                record["source_ip"] = request.source_ip
            self.logger.log(
                logging.ERROR if status >= 500 else self.level,
                json.dumps(record, separators=(",", ":")),
            )


class SecurityHeadersMiddleware:
    """Adds conservative security headers unless the handler already set them."""

    DEFAULTS: Sequence[tuple[str, str]] = (
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Referrer-Policy", "no-referrer"),
        ("Strict-Transport-Security", "max-age=31536000; includeSubDomains"),
        ("Cache-Control", "no-store"),
    )

    def __init__(self, headers: Sequence[tuple[str, str]] | None = None) -> None:
        self.headers = tuple(headers if headers is not None else self.DEFAULTS)

    def __call__(self, request: Request, call_next: CallNext) -> Response:
        response = call_next(request)
        for name, value in self.headers:
            if not response.has_header(name):
                response.headers[name] = value
        return response
