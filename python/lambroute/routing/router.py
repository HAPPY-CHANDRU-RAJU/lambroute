"""Decorator-based route registration and modular routers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, TypeVar

from ..exceptions import RouteConfigurationError
from .route import Route

if TYPE_CHECKING:
    from ..auth import AuthProvider
    from ..request import Request

__all__ = ["RouteDecorators", "Router", "join_paths"]

F = TypeVar("F", bound=Callable[..., Any])


def join_paths(prefix: str, path: str) -> str:
    prefix = prefix.rstrip("/")
    if not path or path == "/":
        return prefix or "/"
    if not path.startswith("/"):
        path = "/" + path
    return prefix + path


class RouteDecorators(ABC):
    """Shared decorator surface for :class:`Router` and :class:`~lambroute.API`."""

    @abstractmethod
    def add_route(self, route: Route) -> Route:
        """Register a fully built route."""

    def route(
        self,
        path: str,
        methods: str | Sequence[str] = ("GET",),
        *,
        summary: str | None = None,
        description: str | None = None,
        tags: Sequence[str] = (),
        status_code: int | None = None,
        request_model: Any = None,
        response_model: Any = None,
        responses: Mapping[int | str, Any] | None = None,
        operation_id: str | None = None,
        deprecated: bool = False,
        include_in_schema: bool = True,
        auth: AuthProvider | None = None,
        public: bool = False,
        authorize: Callable[[Request], bool] | None = None,
        openapi_extra: Mapping[str, Any] | None = None,
    ) -> Callable[[F], F]:
        """Register ``handler`` for one or more methods on ``path``.

        Args:
            path: Route template, e.g. ``/customers/{customer_id}`` or ``/files/{key+}``.
            methods: One method or a sequence of methods.
            summary / description: OpenAPI text (defaults to the docstring).
            tags: OpenAPI tags.
            status_code: Success status code (default 200, or 204 for ``None`` returns).
            request_model: Pydantic model validated against the JSON body.
            response_model: Pydantic model (or type) the return value is validated against.
            responses: Extra OpenAPI responses ``{status: description | {...}}``.
            auth: Authentication provider for this route (overrides the default).
            public: Skip authentication for this route.
            authorize: ``callable(request) -> bool``; ``False`` yields 403.
        """
        method_list = [methods] if isinstance(methods, str) else list(methods)
        if not method_list:
            raise RouteConfigurationError("at least one HTTP method is required")

        def decorator(handler: F) -> F:
            for method in method_list:
                self.add_route(
                    Route(
                        method=method,
                        path=path,
                        handler=handler,
                        summary=summary,
                        description=description,
                        tags=tags,
                        status_code=status_code,
                        request_model=request_model,
                        response_model=response_model,
                        responses=dict(responses or {}),
                        operation_id=operation_id if len(method_list) == 1 else None,
                        deprecated=deprecated,
                        include_in_schema=include_in_schema,
                        auth=auth,
                        public=public,
                        authorize=authorize,
                        openapi_extra=dict(openapi_extra or {}),
                    )
                )
            return handler

        return decorator

    def get(self, path: str, **kwargs: Any) -> Callable[[F], F]:
        return self.route(path, "GET", **kwargs)

    def post(self, path: str, **kwargs: Any) -> Callable[[F], F]:
        return self.route(path, "POST", **kwargs)

    def put(self, path: str, **kwargs: Any) -> Callable[[F], F]:
        return self.route(path, "PUT", **kwargs)

    def patch(self, path: str, **kwargs: Any) -> Callable[[F], F]:
        return self.route(path, "PATCH", **kwargs)

    def delete(self, path: str, **kwargs: Any) -> Callable[[F], F]:
        return self.route(path, "DELETE", **kwargs)

    def options(self, path: str, **kwargs: Any) -> Callable[[F], F]:
        return self.route(path, "OPTIONS", **kwargs)

    def head(self, path: str, **kwargs: Any) -> Callable[[F], F]:
        return self.route(path, "HEAD", **kwargs)


class Router(RouteDecorators):
    """A group of routes sharing a prefix, tags and auth settings.

    Routes are collected here and registered into the application's registry
    when the router is passed to :meth:`API.include_router` (duplicates are
    detected at that point). Routers can include other routers.
    """

    def __init__(
        self,
        prefix: str = "",
        *,
        tags: Sequence[str] = (),
        auth: AuthProvider | None = None,
        public: bool = False,
    ) -> None:
        if prefix and not prefix.startswith("/"):
            prefix = "/" + prefix
        self.prefix = prefix.rstrip("/")
        self.tags = tuple(tags)
        self.auth = auth
        self.public = public
        self._routes: list[Route] = []

    @property
    def routes(self) -> tuple[Route, ...]:
        return tuple(self._routes)

    def add_route(self, route: Route) -> Route:
        self._routes.append(route)
        return route

    def include_router(self, router: Router, *, prefix: str = "") -> None:
        for route in router.prefixed_routes(prefix):
            self._routes.append(route)

    def prefixed_routes(self, extra_prefix: str = "") -> list[Route]:
        """Routes with this router's prefix, tags and auth applied."""
        out = []
        base = join_paths(extra_prefix, self.prefix) if extra_prefix else self.prefix
        for r in self._routes:
            out.append(
                r.copy_with(
                    path=join_paths(base, r.path),
                    tags=tuple(dict.fromkeys((*self.tags, *r.tags))),
                    auth=r.auth or self.auth,
                    public=r.public or self.public,
                )
            )
        return out
