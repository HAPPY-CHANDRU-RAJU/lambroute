"""The single authoritative route registry (runtime routing + OpenAPI)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from .engine import RoutingEngine, create_engine
from .route import Route

__all__ = ["RouteRegistry"]


class RouteRegistry:
    """Owns the route list and the routing engine.

    Route ids are list indices, so a match costs one engine call plus one
    list lookup. ``version`` increments on every change so caches (OpenAPI)
    can invalidate cheaply.
    """

    __slots__ = ("_engine", "_routes", "version")

    def __init__(self, *, strict_slashes: bool = False, engine: str | None = None) -> None:
        self._engine: RoutingEngine = create_engine(strict_slashes, engine)
        self._routes: list[Route] = []
        self.version = 0

    @property
    def engine_name(self) -> str:
        return str(getattr(self._engine, "name", type(self._engine).__name__))

    @property
    def strict_slashes(self) -> bool:
        return self._engine.strict_slashes

    def register(self, route: Route) -> Route:
        route_id = len(self._routes)
        # Engine validates the path and detects duplicates before we commit.
        self._engine.add(route.method, route.path, route_id)
        route.route_id = route_id
        self._routes.append(route)
        self.version += 1
        return route

    def match(self, method: str, path: str) -> tuple[Route | None, Any]:
        """Return ``(route, params)`` or ``(None, allowed_methods)``."""
        route_id, extra = self._engine.match_route(method, path)
        if route_id is None:
            return None, extra
        return self._routes[route_id], extra

    def normalize(self, path: str) -> str:
        return self._engine.normalize(path)

    def __iter__(self) -> Iterator[Route]:
        return iter(self._routes)

    def __len__(self) -> int:
        return len(self._routes)

    def __repr__(self) -> str:
        return f"<RouteRegistry routes={len(self)} engine={self.engine_name}>"
