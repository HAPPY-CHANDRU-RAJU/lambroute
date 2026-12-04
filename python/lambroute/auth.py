"""Authentication extension points.

The core is not coupled to any identity provider or JWT library. A provider
is any object implementing :class:`AuthProvider`; ``authenticate`` returns a
principal (stored on ``request.principal``) or raises
:class:`~lambroute.exceptions.UnauthorizedError`.

Example with PyJWT (not a dependency of lambroute)::

    import jwt

    def verify(token: str, request):
        return jwt.decode(token, PUBLIC_KEY, algorithms=["RS256"], audience="my-api")

    app = API(auth=BearerAuth(verify))
"""

from __future__ import annotations

import hmac
from collections.abc import Callable, Iterable
from typing import Any, Protocol, runtime_checkable

from .exceptions import ForbiddenError, UnauthorizedError
from .request import Request

__all__ = [
    "APIKeyAuth",
    "AuthProvider",
    "BearerAuth",
    "authenticate_request",
]


@runtime_checkable
class AuthProvider(Protocol):
    scheme_name: str

    def authenticate(self, request: Request) -> Any:
        """Return the principal or raise ``UnauthorizedError``."""

    def openapi_scheme(self) -> dict[str, Any]:
        """OpenAPI ``securitySchemes`` entry."""


class APIKeyAuth:
    """API-key authentication from a header (default ``X-API-Key``) or query parameter.

    Provide either ``keys`` (compared in constant time) or ``validator``
    (``callable(key, request) -> principal | None``).
    """

    def __init__(
        self,
        keys: Iterable[str] | None = None,
        *,
        validator: Callable[[str, Request], Any] | None = None,
        name: str = "X-API-Key",
        location: str = "header",
        scheme_name: str = "ApiKeyAuth",
    ) -> None:
        if (keys is None) == (validator is None):
            raise ValueError("provide exactly one of `keys` or `validator`")
        if location not in {"header", "query"}:
            raise ValueError("location must be 'header' or 'query'")
        self._keys = tuple(k.encode() for k in keys) if keys is not None else ()
        if keys is not None and not self._keys:
            raise ValueError("`keys` must not be empty")
        self._validator = validator
        self.name = name
        self.location = location
        self.scheme_name = scheme_name

    def authenticate(self, request: Request) -> Any:
        source = request.headers if self.location == "header" else request.query
        key = source.get(self.name)
        if not key:
            raise UnauthorizedError("Missing API key")
        if self._validator is not None:
            principal = self._validator(key, request)
            if principal is None or principal is False:
                raise UnauthorizedError("Invalid API key")
            return principal
        candidate = key.encode()
        # Compare against every key so timing does not reveal which one matched.
        matched = False
        for valid in self._keys:
            matched |= hmac.compare_digest(candidate, valid)
        if not matched:
            raise UnauthorizedError("Invalid API key")
        return {"type": "api_key"}

    def openapi_scheme(self) -> dict[str, Any]:
        return {"type": "apiKey", "in": self.location, "name": self.name}


class BearerAuth:
    """``Authorization: Bearer <token>`` authentication.

    ``verifier(token, request)`` returns the principal (e.g. decoded JWT
    claims) or ``None``; it may also raise ``UnauthorizedError``. Any other
    exception from the verifier is treated as an invalid token and its
    details are not exposed.
    """

    def __init__(
        self,
        verifier: Callable[[str, Request], Any],
        *,
        bearer_format: str = "JWT",
        scheme_name: str = "BearerAuth",
        realm: str | None = None,
    ) -> None:
        self._verifier = verifier
        self.bearer_format = bearer_format
        self.scheme_name = scheme_name
        self._challenge = f'Bearer realm="{realm}"' if realm else "Bearer"

    def _unauthorized(self, message: str) -> UnauthorizedError:
        return UnauthorizedError(message, headers={"WWW-Authenticate": self._challenge})

    def authenticate(self, request: Request) -> Any:
        header = request.headers.get("authorization")
        if not header:
            raise self._unauthorized("Missing bearer token")
        scheme, _, token = header.partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token:
            raise self._unauthorized("Invalid authorization header")
        try:
            principal = self._verifier(token, request)
        except (UnauthorizedError, ForbiddenError):
            raise
        except Exception:
            raise self._unauthorized("Invalid token") from None
        if principal is None or principal is False:
            raise self._unauthorized("Invalid token")
        return principal

    def openapi_scheme(self) -> dict[str, Any]:
        return {"type": "http", "scheme": "bearer", "bearerFormat": self.bearer_format}


def authenticate_request(
    request: Request,
    provider: AuthProvider | None,
    authorize: Callable[[Request], bool] | None,
) -> None:
    """Run authentication then authorization for a matched route."""
    if provider is not None:
        request.principal = provider.authenticate(request)
    if authorize is not None and not authorize(request):
        raise ForbiddenError()
