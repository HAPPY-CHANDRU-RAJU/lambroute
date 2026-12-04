"""Centralized exception handling."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from .exceptions import HTTPException, ResponseValidationError
from .request import Request
from .response import JSONResponse, Response

__all__ = ["ErrorFormatter", "ExceptionHandler", "ExceptionHandlers", "default_error_formatter"]

logger = logging.getLogger("lambroute")

ExceptionHandler = Callable[[Request, Exception], Any]
ErrorFormatter = Callable[[int, str, str, Any, Request], Any]


def default_error_formatter(
    status: int, code: str, message: str, details: Any, request: Request
) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    if request.request_id:
        error["request_id"] = request.request_id
    return {"error": error}


class ExceptionHandlers:
    """Registry of exception handlers, resolved by the exception's MRO.

    Unhandled non-HTTP exceptions become a generic 500. The exception is
    logged with its traceback server-side; the client sees no stack trace,
    exception message or internal detail unless ``debug=True`` (in which case
    only the exception type and message are included, never the traceback).
    """

    __slots__ = ("_handlers", "debug", "formatter")

    def __init__(self, *, debug: bool = False, formatter: ErrorFormatter | None = None) -> None:
        self._handlers: dict[type[BaseException], ExceptionHandler] = {}
        self.debug = debug
        self.formatter: ErrorFormatter = formatter or default_error_formatter

    def add(self, exc_type: type[BaseException], handler: ExceptionHandler) -> None:
        if not (isinstance(exc_type, type) and issubclass(exc_type, BaseException)):
            raise TypeError("exc_type must be an exception class")
        self._handlers[exc_type] = handler

    def lookup(self, exc: BaseException) -> ExceptionHandler | None:
        for cls in type(exc).__mro__:
            handler = self._handlers.get(cls)
            if handler is not None:
                return handler
        return None

    def error_response(self, exc: HTTPException, request: Request) -> Response:
        body = self.formatter(exc.status_code, exc.error_code, exc.message, exc.details, request)
        return JSONResponse(body, exc.status_code, exc.headers)

    def handle(self, exc: Exception, request: Request) -> Response:
        handler = self.lookup(exc)
        if handler is not None:
            try:
                result = handler(request, exc)
            except Exception as handler_exc:
                if handler_exc is not exc and isinstance(handler_exc, HTTPException):
                    return self._default(handler_exc, request)
                logger.exception("lambroute: exception handler for %s failed", type(exc).__name__)
                return self._internal_error(request, exc)
            if isinstance(result, Response):
                return result
            status = exc.status_code if isinstance(exc, HTTPException) else 500
            return JSONResponse(result, status)
        return self._default(exc, request)

    def _default(self, exc: Exception, request: Request) -> Response:
        if isinstance(exc, ResponseValidationError):
            logger.error(
                "lambroute: response validation failed for %s %s: %s",
                request.method,
                request.route.path if request.route else request.path,
                exc.validation_errors,
            )
            return self._internal_error(request, exc, log=False)
        if isinstance(exc, HTTPException):
            if exc.status_code >= 500:
                logger.error(
                    "lambroute: %r while handling %s %s", exc, request.method, request.path
                )
            return self.error_response(exc, request)
        return self._internal_error(request, exc)

    def _internal_error(self, request: Request, exc: Exception, *, log: bool = True) -> Response:
        if log:
            logger.error(
                "lambroute: unhandled %s while handling %s %s (request_id=%s)",
                type(exc).__name__,
                request.method,
                request.path,
                request.request_id,
                exc_info=exc,
            )
        details = {"exception": type(exc).__name__, "message": str(exc)} if self.debug else None
        body = self.formatter(500, "internal_error", "Internal Server Error", details, request)
        return JSONResponse(body, 500)
