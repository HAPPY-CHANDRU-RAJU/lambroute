"""Developer-facing request object, independent of the API Gateway event shape."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from .datastructures import Headers, QueryParams
from .exceptions import BadRequestError

if TYPE_CHECKING:
    from .routing.route import Route

__all__ = ["Request"]

_UNSET: Any = object()


class Request:
    """An incoming HTTP request.

    Created by an event adapter; handlers receive it by declaring a parameter
    annotated with :class:`Request`.

    Attributes:
        method: Upper-case HTTP method.
        path: Request path used for routing (stage / base-path prefix removed).
        headers: Case-insensitive :class:`Headers`.
        query: :class:`QueryParams` (multi-value aware).
        path_params: Path parameters extracted by the router.
        cookies: Request cookies.
        body: Raw body bytes (base64 already decoded).
        request_id: API Gateway request id (falls back to the Lambda request id).
        source_ip: Client IP reported by API Gateway.
        stage: API Gateway stage name.
        path_prefix: Prefix stripped from the original path (e.g. ``/prod``).
        event: The raw Lambda event (escape hatch; avoid in ordinary handlers).
        lambda_context: The Lambda context object.
        request_context: The raw ``requestContext`` mapping.
        state: Mutable per-request dict for middleware / auth to share data.
        principal: Identity set by the authentication provider, if any.
        route: The matched :class:`Route` (``None`` before matching / on 404).
    """

    __slots__ = (
        "_json",
        "body",
        "cookies",
        "event",
        "headers",
        "lambda_context",
        "method",
        "path",
        "path_params",
        "path_prefix",
        "principal",
        "query",
        "request_context",
        "request_id",
        "route",
        "source_ip",
        "stage",
        "state",
    )

    def __init__(
        self,
        *,
        method: str,
        path: str,
        headers: Headers | None = None,
        query: QueryParams | None = None,
        body: bytes = b"",
        cookies: Mapping[str, str] | None = None,
        path_params: dict[str, str] | None = None,
        request_id: str | None = None,
        source_ip: str | None = None,
        stage: str | None = None,
        path_prefix: str = "",
        event: Mapping[str, Any] | None = None,
        lambda_context: Any = None,
        request_context: Mapping[str, Any] | None = None,
    ) -> None:
        self.method = method.upper()
        self.path = path
        self.headers = headers if headers is not None else Headers()
        self.query = query if query is not None else QueryParams()
        self.body = body
        self.cookies: dict[str, str] = dict(cookies or {})
        self.path_params: dict[str, str] = path_params if path_params is not None else {}
        self.request_id = request_id
        self.source_ip = source_ip
        self.stage = stage
        self.path_prefix = path_prefix
        self.event: Mapping[str, Any] = event if event is not None else {}
        self.lambda_context = lambda_context
        self.request_context: Mapping[str, Any] = request_context or {}
        self.state: dict[str, Any] = {}
        self.principal: Any = None
        self.route: Route | None = None
        self._json: Any = _UNSET

    # Convenience aliases -------------------------------------------------
    @property
    def query_params(self) -> QueryParams:
        return self.query

    @property
    def content_type(self) -> str | None:
        value = self.headers.get("content-type")
        return value.split(";", 1)[0].strip().lower() if value else None

    @property
    def text(self) -> str:
        """Body decoded as UTF-8. Raises :class:`BadRequestError` if not valid UTF-8."""
        try:
            return self.body.decode("utf-8")
        except UnicodeDecodeError:
            raise BadRequestError("Request body is not valid UTF-8") from None

    def json(self) -> Any:
        """Parse the body as JSON (cached). Returns ``None`` for an empty body.

        Raises:
            BadRequestError: the body is not valid JSON.
        """
        if self._json is _UNSET:
            if not self.body.strip():
                self._json = None
            else:
                try:
                    self._json = json.loads(self.body)
                except (ValueError, UnicodeDecodeError):
                    raise BadRequestError("Request body is not valid JSON") from None
        return self._json

    def __repr__(self) -> str:
        return f"<Request {self.method} {self.path} id={self.request_id!r}>"
