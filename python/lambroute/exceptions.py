"""Exception hierarchy.

Two families:

* :class:`HTTPException` and subclasses are *request-time* errors that map to
  an HTTP response. Raise them from handlers, middleware or auth providers.
* :class:`LambrouteError` subclasses that are not HTTP errors signal
  *configuration* problems (bad route definitions, unsupported events) and are
  raised to the developer, never rendered to clients.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Any

__all__ = [
    "BadRequestError",
    "ConflictError",
    "ForbiddenError",
    "HTTPException",
    "InternalServerError",
    "LambrouteError",
    "MethodNotAllowedError",
    "NotFoundError",
    "RequestValidationError",
    "ResponseValidationError",
    "RouteConfigurationError",
    "ServiceUnavailableError",
    "TooManyRequestsError",
    "UnauthorizedError",
    "UnsupportedEventError",
]


class LambrouteError(Exception):
    """Base class for every exception raised by lambroute."""


class RouteConfigurationError(LambrouteError, ValueError):
    """A route definition is invalid, duplicated or conflicting.

    ``code`` is one of ``invalid_path``, ``invalid_method``, ``duplicate_route``,
    ``conflicting_parameter`` or ``invalid_signature``.
    """

    def __init__(self, message: str, *, code: str = "invalid_route") -> None:
        super().__init__(message)
        self.code = code


class UnsupportedEventError(LambrouteError, TypeError):
    """The Lambda event is not in a format any registered adapter understands."""


class HTTPException(LambrouteError):
    """An error that is rendered as an HTTP response.

    Args:
        status_code: HTTP status code.
        message: Client-safe message. Defaults to the standard reason phrase.
        error_code: Stable machine-readable code (e.g. ``"not_found"``).
        details: Optional client-safe structured details.
        headers: Extra response headers (e.g. ``WWW-Authenticate``).
    """

    status_code: int = 500
    error_code: str = "http_error"

    def __init__(
        self,
        status_code: int | None = None,
        message: str | None = None,
        *,
        error_code: str | None = None,
        details: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code
        if message is None:
            try:
                message = HTTPStatus(self.status_code).phrase
            except ValueError:
                message = "Error"
        super().__init__(message)
        self.message = message
        self.details = details
        self.headers: dict[str, str] = dict(headers or {})

    def __repr__(self) -> str:
        return f"{type(self).__name__}(status_code={self.status_code}, message={self.message!r})"


class BadRequestError(HTTPException):
    status_code = 400
    error_code = "bad_request"

    def __init__(self, message: str | None = None, **kwargs: Any) -> None:
        super().__init__(None, message, **kwargs)


class UnauthorizedError(HTTPException):
    status_code = 401
    error_code = "unauthorized"

    def __init__(self, message: str | None = None, **kwargs: Any) -> None:
        super().__init__(None, message, **kwargs)


class ForbiddenError(HTTPException):
    status_code = 403
    error_code = "forbidden"

    def __init__(self, message: str | None = None, **kwargs: Any) -> None:
        super().__init__(None, message, **kwargs)


class NotFoundError(HTTPException):
    status_code = 404
    error_code = "not_found"

    def __init__(self, message: str | None = None, **kwargs: Any) -> None:
        super().__init__(None, message, **kwargs)


class MethodNotAllowedError(HTTPException):
    status_code = 405
    error_code = "method_not_allowed"

    def __init__(
        self, allowed_methods: Sequence[str] = (), message: str | None = None, **kwargs: Any
    ) -> None:
        super().__init__(None, message, **kwargs)
        self.allowed_methods = tuple(allowed_methods)
        if self.allowed_methods:
            self.headers.setdefault("Allow", ", ".join(self.allowed_methods))


class ConflictError(HTTPException):
    status_code = 409
    error_code = "conflict"

    def __init__(self, message: str | None = None, **kwargs: Any) -> None:
        super().__init__(None, message, **kwargs)


class RequestValidationError(HTTPException):
    """Request data failed validation. ``details`` is a list of error dicts:
    ``{"loc": [...], "msg": str, "type": str}``."""

    status_code = 422
    error_code = "validation_error"

    def __init__(
        self, errors: Sequence[Mapping[str, Any]], message: str = "Request validation failed"
    ) -> None:
        super().__init__(None, message, details=[dict(e) for e in errors])

    @property
    def errors(self) -> list[dict[str, Any]]:
        return list(self.details)


class TooManyRequestsError(HTTPException):
    status_code = 429
    error_code = "too_many_requests"

    def __init__(self, message: str | None = None, **kwargs: Any) -> None:
        super().__init__(None, message, **kwargs)


class InternalServerError(HTTPException):
    status_code = 500
    error_code = "internal_error"

    def __init__(self, message: str | None = None, **kwargs: Any) -> None:
        super().__init__(None, message, **kwargs)


class ResponseValidationError(InternalServerError):
    """A handler's return value did not match its declared ``response_model``.

    Rendered as a generic 500: the details are logged, never sent to clients.
    """

    def __init__(self, errors: Sequence[Mapping[str, Any]]) -> None:
        super().__init__("Internal Server Error")
        self.validation_errors = [dict(e) for e in errors]


class ServiceUnavailableError(HTTPException):
    status_code = 503
    error_code = "service_unavailable"

    def __init__(self, message: str | None = None, **kwargs: Any) -> None:
        super().__init__(None, message, **kwargs)
