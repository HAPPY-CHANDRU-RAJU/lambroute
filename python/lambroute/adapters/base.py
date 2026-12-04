"""Event adapter contract and shared helpers.

Adapters isolate every AWS-specific event shape from the core. To support a
new event source (e.g. ALB), subclass :class:`EventAdapter` and pass it to
``API(adapters=[...])``.
"""

from __future__ import annotations

import base64
import binascii
from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ..exceptions import BadRequestError, UnsupportedEventError
from ..request import Request
from ..response import Response

__all__ = [
    "AdapterSelector",
    "EventAdapter",
    "decode_body",
    "encode_body",
    "parse_cookie_header",
    "strip_prefix",
]


class EventAdapter(ABC):
    """Converts a Lambda event to a :class:`Request` and a :class:`Response` back."""

    name: str = "adapter"
    #: Whether path parameters must be percent-decoded after matching.
    path_is_encoded: bool = False

    @abstractmethod
    def can_handle(self, event: Mapping[str, Any]) -> bool: ...

    @abstractmethod
    def to_request(
        self, event: Mapping[str, Any], context: Any, strip_prefixes: Sequence[str] = ()
    ) -> Request: ...

    @abstractmethod
    def to_lambda_response(self, response: Response, request: Request) -> dict[str, Any]: ...


class AdapterSelector:
    """Factory choosing the first adapter that recognises the event."""

    __slots__ = ("_adapters", "_last")

    def __init__(self, adapters: Iterable[EventAdapter]) -> None:
        self._adapters = tuple(adapters)
        if not self._adapters:
            raise ValueError("at least one event adapter is required")
        self._last: EventAdapter | None = None

    @property
    def adapters(self) -> tuple[EventAdapter, ...]:
        return self._adapters

    def select(self, event: Any) -> EventAdapter:
        if not isinstance(event, Mapping):
            raise UnsupportedEventError(
                f"Lambda event must be a mapping, got {type(event).__name__}"
            )
        # A function is normally wired to one event source: try the last hit first.
        last = self._last
        if last is not None and last.can_handle(event):
            return last
        for adapter in self._adapters:
            if adapter.can_handle(event):
                self._last = adapter
                return adapter
        raise UnsupportedEventError(
            "Unsupported Lambda event: expected an API Gateway REST API, HTTP API "
            "(payload 1.0/2.0) or Lambda Function URL event"
        )


def decode_body(body: str | None, is_base64: bool) -> bytes:
    if not body:
        return b""
    if is_base64:
        try:
            return base64.b64decode(body, validate=True)
        except (binascii.Error, ValueError):
            raise BadRequestError("Request body is not valid base64") from None
    return body.encode("utf-8")


def encode_body(response: Response) -> tuple[str, bool]:
    body = response.body
    if body is None:
        return "", False
    if isinstance(body, bytes | bytearray):
        return base64.b64encode(bytes(body)).decode("ascii"), True
    return body, False


def parse_cookie_header(values: Iterable[str]) -> dict[str, str]:
    """Lenient cookie parsing (never raises on malformed input)."""
    cookies: dict[str, str] = {}
    for header in values:
        for part in header.split(";"):
            name, sep, value = part.strip().partition("=")
            if sep and name:
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] == '"':
                    value = value[1:-1]
                cookies.setdefault(name, value)
    return cookies


def strip_prefix(path: str, prefixes: Sequence[str]) -> tuple[str, str]:
    """Remove the first matching prefix. Returns ``(path, removed_prefix)``."""
    for raw_prefix in prefixes:
        prefix = "/" + raw_prefix.strip("/")
        if prefix == "/":
            continue
        if path == prefix:
            return "/", prefix
        if path.startswith(prefix + "/"):
            return path[len(prefix) :], prefix
    return path, ""
