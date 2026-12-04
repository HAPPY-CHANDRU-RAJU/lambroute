"""Parameter markers for explicit binding and OpenAPI metadata.

Usage (either form)::

    def search(limit: int = Query(20, description="Page size")): ...
    def search(limit: Annotated[int, Query(description="Page size")] = 20): ...
"""

from __future__ import annotations

from typing import Any

__all__ = ["Body", "Header", "Param", "Path", "Query"]


class _Required:
    __slots__ = ()

    def __repr__(self) -> str:
        return "..."


REQUIRED: Any = _Required()


class Param:
    """Base marker. ``default`` of ``...`` (Ellipsis) means required."""

    kind: str = "query"
    __slots__ = ("alias", "default", "deprecated", "description", "example", "include_in_schema")

    def __init__(
        self,
        default: Any = REQUIRED,
        *,
        alias: str | None = None,
        description: str | None = None,
        example: Any = None,
        deprecated: bool = False,
        include_in_schema: bool = True,
    ) -> None:
        self.default = REQUIRED if default is Ellipsis else default
        self.alias = alias
        self.description = description
        self.example = example
        self.deprecated = deprecated
        self.include_in_schema = include_in_schema

    @property
    def required(self) -> bool:
        return self.default is REQUIRED

    def __repr__(self) -> str:
        return f"{type(self).__name__}(default={self.default!r}, alias={self.alias!r})"


class Query(Param):
    kind = "query"
    __slots__ = ()


class Path(Param):
    kind = "path"
    __slots__ = ()


class Header(Param):
    """Header parameter. Without ``alias``, ``x_api_key`` reads header ``x-api-key``."""

    kind = "header"
    __slots__ = ()


class Body(Param):
    """Bind the (JSON) request body. Implied for Pydantic-model annotations."""

    kind = "body"
    __slots__ = ("media_type",)

    def __init__(
        self, default: Any = REQUIRED, *, media_type: str = "application/json", **kwargs: Any
    ) -> None:
        super().__init__(default, **kwargs)
        self.media_type = media_type
