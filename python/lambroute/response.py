"""Response objects and serialization strategies."""

from __future__ import annotations

import base64
import dataclasses
import datetime as _dt
import decimal
import enum
import json
import uuid
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from .validation import dump_model, is_pydantic_instance

if TYPE_CHECKING:
    from .request import Request
    from .routing.route import Route

__all__ = [
    "DefaultSerializer",
    "HTMLResponse",
    "JSONResponse",
    "Response",
    "ResponseSerializer",
    "json_default",
]


def json_default(obj: Any) -> Any:
    """``json.dumps`` fallback for common non-JSON-native types."""
    if is_pydantic_instance(obj):
        return dump_model(obj)
    if isinstance(obj, _dt.datetime | _dt.date | _dt.time):
        return obj.isoformat()
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if isinstance(obj, decimal.Decimal):
        # Integral decimals (common from DynamoDB) serialize as ints.
        return int(obj) if obj == obj.to_integral_value() else float(obj)
    if isinstance(obj, enum.Enum):
        return obj.value
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    if isinstance(obj, set | frozenset | tuple):
        return list(obj)
    if isinstance(obj, bytes):
        return base64.b64encode(obj).decode("ascii")
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _dumps(content: Any) -> str:
    return json.dumps(content, default=json_default, separators=(",", ":"), ensure_ascii=False)


class Response:
    """An HTTP response.

    ``body`` may be ``str``, ``bytes`` or ``None``. Bytes bodies are base64
    encoded for API Gateway automatically.
    """

    __slots__ = ("body", "cookies", "headers", "status_code")

    def __init__(
        self,
        body: str | bytes | None = None,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        *,
        content_type: str | None = None,
        cookies: list[str] | None = None,
    ) -> None:
        self.body = body
        self.status_code = int(status_code)
        self.headers: dict[str, str] = dict(headers or {})
        if content_type is not None and not self.has_header("content-type"):
            self.headers["Content-Type"] = content_type
        self.cookies: list[str] = list(cookies or [])

    def has_header(self, name: str) -> bool:
        lowered = name.lower()
        return any(k.lower() == lowered for k in self.headers)

    def set_header(self, name: str, value: str) -> None:
        """Set a header, replacing any existing header with the same name (any case)."""
        lowered = name.lower()
        for key in [k for k in self.headers if k.lower() == lowered]:
            del self.headers[key]
        self.headers[name] = value

    def get_header(self, name: str) -> str | None:
        lowered = name.lower()
        for key, value in self.headers.items():
            if key.lower() == lowered:
                return value
        return None

    @property
    def is_binary(self) -> bool:
        return isinstance(self.body, bytes | bytearray)

    def __repr__(self) -> str:
        return f"<{type(self).__name__} status={self.status_code}>"


class JSONResponse(Response):
    """A response whose ``content`` is serialized to JSON."""

    __slots__ = ()

    def __init__(
        self,
        content: Any = None,
        status_code: int = 200,
        headers: Mapping[str, str] | None = None,
        *,
        cookies: list[str] | None = None,
    ) -> None:
        super().__init__(
            _dumps(content),
            status_code,
            headers,
            content_type="application/json",
            cookies=cookies,
        )


class HTMLResponse(Response):
    __slots__ = ()

    def __init__(
        self, content: str, status_code: int = 200, headers: Mapping[str, str] | None = None
    ) -> None:
        super().__init__(content, status_code, headers, content_type="text/html; charset=utf-8")


@runtime_checkable
class ResponseSerializer(Protocol):
    """Strategy that turns a handler's return value into a :class:`Response`.

    Implement this to enforce a custom response envelope across an API.
    """

    def serialize(
        self, content: Any, status_code: int, request: Request, route: Route
    ) -> Response: ...


class DefaultSerializer:
    """Default return-value conversion.

    ============================  =========================================
    Return value                  Response
    ============================  =========================================
    ``Response``                  returned unchanged
    ``None``                      empty body, ``204`` unless a status is set
    ``str``                       ``text/plain``
    ``bytes``                     ``application/octet-stream`` (base64)
    dict, list, numbers, bool,    ``application/json``
    pydantic models, dataclasses
    ============================  =========================================

    Args:
        envelope: Optional callable wrapping every JSON payload,
            e.g. ``lambda data, request: {"success": True, "data": data}``.
    """

    __slots__ = ("envelope",)

    def __init__(self, envelope: Callable[[Any, Request], Any] | None = None) -> None:
        self.envelope = envelope

    def serialize(self, content: Any, status_code: int, request: Request, route: Route) -> Response:
        if isinstance(content, Response):
            return content
        if content is None and self.envelope is None:
            return Response(None, 204 if route.status_code is None else status_code)
        if isinstance(content, bytes | bytearray):
            return Response(bytes(content), status_code, content_type="application/octet-stream")
        if isinstance(content, str) and self.envelope is None:
            return Response(content, status_code, content_type="text/plain; charset=utf-8")
        if self.envelope is not None:
            content = self.envelope(content, request)
        return JSONResponse(content, status_code)
