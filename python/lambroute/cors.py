"""CORS policy."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from .request import Request
from .response import Response

__all__ = ["CORSConfig"]


@dataclass(frozen=True, slots=True)
class CORSConfig:
    """Cross-Origin Resource Sharing policy.

    Args:
        allow_origins: Exact origins, or ``("*",)`` for any origin.
        allow_origin_regex: Optional regex matched (fully) against the origin.
        allow_methods: Methods advertised in preflight responses.
        allow_headers: Request headers allowed in preflight responses.
        expose_headers: Response headers exposed to the browser.
        allow_credentials: Send ``Access-Control-Allow-Credentials``. Cannot be
            combined with the ``"*"`` origin wildcard.
        max_age: Preflight cache lifetime in seconds.
    """

    allow_origins: Sequence[str] = ("*",)
    allow_origin_regex: str | None = None
    allow_methods: Sequence[str] = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
    allow_headers: Sequence[str] = (
        "Authorization",
        "Content-Type",
        "X-API-Key",
        "X-Requested-With",
    )
    expose_headers: Sequence[str] = ()
    allow_credentials: bool = False
    max_age: int = 600
    _regex: re.Pattern[str] | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "allow_origins", tuple(self.allow_origins))
        object.__setattr__(self, "allow_methods", tuple(m.upper() for m in self.allow_methods))
        object.__setattr__(self, "allow_headers", tuple(self.allow_headers))
        object.__setattr__(self, "expose_headers", tuple(self.expose_headers))
        if self.allow_credentials and "*" in self.allow_origins:
            raise ValueError("allow_credentials=True cannot be used with allow_origins=('*',)")
        if self.allow_origin_regex:
            object.__setattr__(self, "_regex", re.compile(self.allow_origin_regex))

    @property
    def _wildcard(self) -> bool:
        return "*" in self.allow_origins

    def is_origin_allowed(self, origin: str) -> bool:
        if self._wildcard or origin in self.allow_origins:
            return True
        return bool(self._regex and self._regex.fullmatch(origin))

    def _origin_headers(self, origin: str) -> dict[str, str]:
        headers = {"Access-Control-Allow-Origin": "*" if self._wildcard else origin}
        if not self._wildcard:
            headers["Vary"] = "Origin"
        if self.allow_credentials:
            headers["Access-Control-Allow-Credentials"] = "true"
        return headers

    def is_preflight(self, request: Request) -> bool:
        return (
            request.method == "OPTIONS"
            and "origin" in request.headers
            and "access-control-request-method" in request.headers
        )

    def preflight_response(self, request: Request) -> Response:
        origin = request.headers.get("origin", "")
        if not self.is_origin_allowed(origin):
            return Response(None, 403)
        headers = self._origin_headers(origin)
        headers["Access-Control-Allow-Methods"] = ", ".join(self.allow_methods)
        requested = request.headers.get("access-control-request-headers")
        if self.allow_headers == ("*",) and requested:
            headers["Access-Control-Allow-Headers"] = requested
        else:
            headers["Access-Control-Allow-Headers"] = ", ".join(self.allow_headers)
        headers["Access-Control-Max-Age"] = str(self.max_age)
        return Response(None, 204, headers)

    def apply(self, request: Request, response: Response) -> None:
        """Add CORS headers to an actual (non-preflight) response."""
        origin = request.headers.get("origin")
        if not origin or not self.is_origin_allowed(origin):
            return
        for key, value in self._origin_headers(origin).items():
            if key == "Vary" and response.has_header("Vary"):
                existing = response.get_header("Vary") or ""
                if "origin" not in existing.lower():
                    response.set_header("Vary", f"{existing}, Origin")
                continue
            response.set_header(key, value)
        if self.expose_headers:
            response.set_header("Access-Control-Expose-Headers", ", ".join(self.expose_headers))
