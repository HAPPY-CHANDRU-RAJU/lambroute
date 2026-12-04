"""lambroute: a lightweight, Rust-accelerated REST API framework for AWS Lambda.

Quick start::

    from lambroute import API

    app = API(title="Customer API", version="1.0.0", swagger=True)

    @app.get("/customers/{customer_id}")
    def get_customer(customer_id: str):
        return {"customer_id": customer_id}

    def lambda_handler(event, context):
        return app.resolve(event, context)
"""

from __future__ import annotations

from ._version import __version__
from .application import API
from .auth import APIKeyAuth, AuthProvider, BearerAuth
from .cors import CORSConfig
from .datastructures import Headers, QueryParams
from .exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    HTTPException,
    InternalServerError,
    LambrouteError,
    MethodNotAllowedError,
    NotFoundError,
    RequestValidationError,
    ResponseValidationError,
    RouteConfigurationError,
    ServiceUnavailableError,
    TooManyRequestsError,
    UnauthorizedError,
    UnsupportedEventError,
)
from .middleware import RequestLoggingMiddleware, SecurityHeadersMiddleware
from .params import Body, Header, Path, Query
from .request import Request
from .response import DefaultSerializer, HTMLResponse, JSONResponse, Response, ResponseSerializer
from .routing.engine import ENGINE_NAME, NATIVE_AVAILABLE
from .routing.router import Router

__all__ = [
    "API",
    "ENGINE_NAME",
    "NATIVE_AVAILABLE",
    "APIKeyAuth",
    "AuthProvider",
    "BadRequestError",
    "BearerAuth",
    "Body",
    "CORSConfig",
    "ConflictError",
    "DefaultSerializer",
    "ForbiddenError",
    "HTMLResponse",
    "HTTPException",
    "Header",
    "Headers",
    "InternalServerError",
    "JSONResponse",
    "LambrouteError",
    "MethodNotAllowedError",
    "NotFoundError",
    "Path",
    "Query",
    "QueryParams",
    "Request",
    "RequestLoggingMiddleware",
    "RequestValidationError",
    "Response",
    "ResponseSerializer",
    "ResponseValidationError",
    "RouteConfigurationError",
    "Router",
    "SecurityHeadersMiddleware",
    "ServiceUnavailableError",
    "TooManyRequestsError",
    "UnauthorizedError",
    "UnsupportedEventError",
    "__version__",
]
