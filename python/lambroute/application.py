"""The :class:`API` application: wiring of independent components."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any, TypeVar
from urllib.parse import unquote

from .adapters import AdapterSelector, EventAdapter, default_adapters
from .auth import AuthProvider, authenticate_request
from .config import env_flag
from .cors import CORSConfig
from .documentation.openapi import OpenAPIGenerator
from .documentation.swagger import DEFAULT_REDOC_JS, DEFAULT_SWAGGER_CDN, redoc_html, swagger_html
from .exception_handlers import ErrorFormatter, ExceptionHandler, ExceptionHandlers
from .exceptions import MethodNotAllowedError, NotFoundError
from .middleware import Middleware, MiddlewareStack
from .request import Request
from .response import DefaultSerializer, HTMLResponse, JSONResponse, Response, ResponseSerializer
from .routing.dispatcher import Dispatcher
from .routing.registry import RouteRegistry
from .routing.route import Route
from .routing.router import RouteDecorators, Router

__all__ = ["API"]

logger = logging.getLogger("lambroute")
logger.addHandler(logging.NullHandler())

E = TypeVar("E", bound=ExceptionHandler)


class API(RouteDecorators):
    """A lambroute application.

    Args:
        title / version / description: OpenAPI info.
        swagger: Serve ``docs_url``, ``openapi_url`` (and ``redoc_url``).
            ``LAMBROUTE_DOCS_ENABLED=false`` overrides this to off.
        docs_url / openapi_url / redoc_url: Documentation paths (``None`` disables one).
        docs_auth: Protect documentation with this auth provider. When unset the
            docs are public.
        auth: Default authentication provider for every route (opt out per
            route with ``public=True``).
        cors: :class:`CORSConfig` or ``True`` for the permissive default.
        debug: Include exception type/message in 500 bodies (never tracebacks).
            Defaults to ``LAMBROUTE_DEBUG``.
        strict_slashes: Treat ``/a`` and ``/a/`` as different routes.
        strip_prefixes: Path prefixes removed before routing (custom domain
            base-path mappings), e.g. ``["/api"]``.
        serializer: :class:`ResponseSerializer` strategy for return values.
        error_formatter: ``(status, code, message, details, request) -> body``.
        adapters: Event adapters to use (default: HTTP API v2 + v1/REST).
        engine: Force ``"native"`` or ``"python"`` routing (default: auto).
        servers / openapi_tags / contact / license_info: Extra OpenAPI metadata.
    """

    def __init__(
        self,
        title: str = "lambroute API",
        version: str = "1.0.0",
        description: str | None = None,
        *,
        swagger: bool = False,
        docs_url: str | None = "/docs",
        openapi_url: str | None = "/openapi.json",
        redoc_url: str | None = "/redoc",
        docs_auth: AuthProvider | None = None,
        swagger_cdn_url: str = DEFAULT_SWAGGER_CDN,
        redoc_js_url: str = DEFAULT_REDOC_JS,
        swagger_ui_parameters: dict[str, Any] | None = None,
        auth: AuthProvider | None = None,
        cors: CORSConfig | bool | None = None,
        debug: bool | None = None,
        strict_slashes: bool = False,
        strip_prefixes: Sequence[str] = (),
        serializer: ResponseSerializer | None = None,
        error_formatter: ErrorFormatter | None = None,
        adapters: Sequence[EventAdapter] | None = None,
        engine: str | None = None,
        servers: Sequence[Mapping[str, Any]] = (),
        openapi_tags: Sequence[Mapping[str, Any]] = (),
        contact: Mapping[str, Any] | None = None,
        license_info: Mapping[str, Any] | None = None,
    ) -> None:
        self.title = title
        self.version = version
        self.description = description
        self.default_auth = auth
        self.cors: CORSConfig | None = CORSConfig() if cors is True else (cors or None)
        self.strip_prefixes = tuple(strip_prefixes)

        self._registry = RouteRegistry(strict_slashes=strict_slashes, engine=engine)
        self._adapters = AdapterSelector(adapters if adapters is not None else default_adapters())
        self._exceptions = ExceptionHandlers(
            debug=bool(env_flag("LAMBROUTE_DEBUG", False)) if debug is None else debug,
            formatter=error_formatter,
        )
        self._middleware = MiddlewareStack()
        self._dispatcher = Dispatcher(serializer or DefaultSerializer())
        self._openapi = OpenAPIGenerator(
            title=title,
            version=version,
            description=description,
            servers=servers,
            tags=openapi_tags,
            contact=contact,
            license_info=license_info,
        )
        self._openapi_cache: tuple[int, dict[str, Any]] | None = None

        self.docs_enabled = swagger and env_flag("LAMBROUTE_DOCS_ENABLED", True) is not False
        if self.docs_enabled:
            self._register_docs(
                docs_url,
                openapi_url,
                redoc_url,
                docs_auth,
                swagger_cdn_url,
                redoc_js_url,
                swagger_ui_parameters,
            )

    # ----------------------------------------------------------------- routes
    @property
    def routes(self) -> tuple[Route, ...]:
        return tuple(self._registry)

    @property
    def registry(self) -> RouteRegistry:
        return self._registry

    @property
    def engine_name(self) -> str:
        """``"native"`` (Rust) or ``"python"``."""
        return self._registry.engine_name

    @property
    def debug(self) -> bool:
        return self._exceptions.debug

    def add_route(self, route: Route) -> Route:
        return self._registry.register(route)

    def include_router(self, router: Router, *, prefix: str = "") -> None:
        """Register every route of ``router`` (with its prefix, tags and auth)."""
        for route in router.prefixed_routes(prefix):
            self._registry.register(route)

    # ------------------------------------------------------------- middleware
    def add_middleware(self, middleware: Middleware) -> None:
        """Append middleware. The first added is the outermost."""
        self._middleware.add(middleware)

    def middleware(self, func: Middleware) -> Middleware:
        """Decorator form of :meth:`add_middleware`."""
        self.add_middleware(func)
        return func

    # ------------------------------------------------------------- exceptions
    def add_exception_handler(
        self, exc_type: type[BaseException], handler: ExceptionHandler
    ) -> None:
        self._exceptions.add(exc_type, handler)

    def exception_handler(self, exc_type: type[BaseException]) -> Callable[[E], E]:
        """Decorator: ``@app.exception_handler(MyError)`` on ``(request, exc) -> Response``."""

        def decorator(func: E) -> E:
            self._exceptions.add(exc_type, func)
            return func

        return decorator

    # ---------------------------------------------------------------- openapi
    def openapi(self) -> dict[str, Any]:
        """The OpenAPI document (cached until routes change)."""
        cache = self._openapi_cache
        if cache is not None and cache[0] == self._registry.version:
            return cache[1]
        doc = self._openapi.generate(self._registry, self.default_auth)
        self._openapi_cache = (self._registry.version, doc)
        return doc

    def _register_docs(
        self,
        docs_url: str | None,
        openapi_url: str | None,
        redoc_url: str | None,
        docs_auth: AuthProvider | None,
        cdn: str,
        redoc_js: str,
        ui_params: dict[str, Any] | None,
    ) -> None:
        if openapi_url is None:
            return
        opts: dict[str, Any] = {
            "include_in_schema": False,
            "auth": docs_auth,
            "public": docs_auth is None,
        }
        spec_url = openapi_url

        @self.get(spec_url, **opts)
        def openapi_json() -> Response:
            return JSONResponse(self.openapi())

        if docs_url is not None:

            @self.get(docs_url, **opts)
            def swagger_ui(request: Request) -> Response:
                return HTMLResponse(
                    swagger_html(
                        title=self.title,
                        openapi_url=request.path_prefix + spec_url,
                        cdn_url=cdn,
                        ui_parameters=ui_params,
                    )
                )

        if redoc_url is not None:

            @self.get(redoc_url, **opts)
            def redoc(request: Request) -> Response:
                return HTMLResponse(
                    redoc_html(
                        title=self.title,
                        openapi_url=request.path_prefix + spec_url,
                        js_url=redoc_js,
                    )
                )

    # ---------------------------------------------------------------- runtime
    def __call__(self, event: Mapping[str, Any], context: Any = None) -> dict[str, Any]:
        """Allows ``lambda_handler = app``."""
        return self.resolve(event, context)

    def resolve(self, event: Mapping[str, Any], context: Any = None) -> dict[str, Any]:
        """Process an API Gateway event and return a Lambda proxy response.

        Raises:
            UnsupportedEventError: the event is not an API Gateway / Function URL event.
        """
        adapter = self._adapters.select(event)
        try:
            request = adapter.to_request(event, context, self.strip_prefixes)
        except Exception as exc:  # e.g. malformed base64 body
            request = Request(
                method=str(event.get("httpMethod") or "GET"),
                path="/",
                event=event,
                lambda_context=context,
            )
            return adapter.to_lambda_response(self._exceptions.handle(exc, request), request)

        try:
            response = self.handle(request, path_is_encoded=adapter.path_is_encoded)
        except Exception as exc:  # raised by middleware
            response = self._exceptions.handle(exc, request)
        self._finalize(request, response)
        return adapter.to_lambda_response(response, request)

    def handle(self, request: Request, *, path_is_encoded: bool = False) -> Response:
        """Route ``request`` through CORS preflight, middleware and the endpoint.

        Adapter-independent entry point (useful for custom integrations).
        """
        cors = self.cors
        route, extra = self._registry.match(request.method, request.path)
        if route is not None:
            if path_is_encoded:
                extra = {k: unquote(v) if "%" in v else v for k, v in extra.items()}
            request.route = route
            request.path_params = extra
        elif cors is not None and cors.is_preflight(request):
            return cors.preflight_response(request)
        else:
            request.state["allowed_methods"] = extra
        return self._middleware.build(self._endpoint)(request)

    def _endpoint(self, request: Request) -> Response:
        try:
            route = request.route
            if route is None:
                allowed = request.state.get("allowed_methods") or ()
                if allowed:
                    raise MethodNotAllowedError(allowed)
                raise NotFoundError()
            provider = None if route.public else (route.auth or self.default_auth)
            if provider is not None or route.authorize is not None:
                authenticate_request(request, provider, route.authorize)
            return self._dispatcher.invoke(route, request)
        except Exception as exc:
            return self._exceptions.handle(exc, request)

    def _finalize(self, request: Request, response: Response) -> None:
        if self.cors is not None:
            self.cors.apply(request, response)
        if request.method == "HEAD":
            response.body = None
