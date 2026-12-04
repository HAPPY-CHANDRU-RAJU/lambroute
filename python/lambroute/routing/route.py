"""Route definition and the handler binding plan (computed once per route)."""

from __future__ import annotations

import contextlib
import copy
import inspect
import logging
import re
import types
import typing
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..exceptions import RouteConfigurationError
from ..params import REQUIRED, Param
from ..request import Request
from ..validation import build_coercer, is_pydantic_model

if TYPE_CHECKING:
    from ..auth import AuthProvider

logger = logging.getLogger("lambroute")

__all__ = ["HTTP_METHODS", "ParamSpec", "Route", "path_parameter_names"]

HTTP_METHODS: tuple[str, ...] = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD")
_PATH_PARAM_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\+?\}")


def path_parameter_names(path: str) -> list[str]:
    return _PATH_PARAM_RE.findall(path)


@dataclass(slots=True, frozen=True)
class ParamSpec:
    """How one handler parameter is populated."""

    name: str
    kind: str  # request | path | query | header | body | path_kwargs
    alias: str
    annotation: Any
    default: Any
    coerce: Callable[[Any], Any] | None = None
    is_sequence: bool = False
    marker: Param | None = None

    @property
    def required(self) -> bool:
        return self.default is REQUIRED

    def default_value(self) -> Any:
        # Copy mutable defaults so one request can never leak into another.
        if isinstance(self.default, list | dict | set):
            return copy.copy(self.default)
        return self.default


def _resolve_hints(handler: Callable[..., Any]) -> dict[str, Any]:
    try:
        return typing.get_type_hints(handler, include_extras=True)
    except Exception:
        logger.debug("get_type_hints failed for %r; resolving annotations one by one", handler)
    target = inspect.unwrap(handler)
    namespace: dict[str, Any] = dict(getattr(target, "__globals__", {}))
    with contextlib.suppress(TypeError, ValueError):
        namespace.update(inspect.getclosurevars(target).nonlocals)
    resolved: dict[str, Any] = {}
    for name, raw in getattr(handler, "__annotations__", {}).items():
        value = raw
        if isinstance(raw, str):
            # Unresolvable strings stay strings and are reported by the caller.
            with contextlib.suppress(Exception):
                value = eval(raw, namespace)  # noqa: S307 - the handler's own annotations
        resolved[name] = value
    return resolved


def _unwrap_optional(annotation: Any) -> Any:
    """``Optional[X]`` -> ``X`` when X is ``Annotated[...]`` or a ``Request`` type.

    Python 3.10's ``get_type_hints`` wraps parameters defaulting to ``None`` in
    ``Optional[...]``, hiding ``Annotated`` markers and ``Request`` annotations.
    """
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        if len(args) == 1 and (
            typing.get_origin(args[0]) is typing.Annotated or _is_request_type(args[0])
        ):
            return args[0]
    return annotation


def _split_annotated(annotation: Any) -> tuple[Any, Param | None]:
    """Separate a lambroute marker from ``Annotated`` metadata, keeping the rest
    (e.g. ``annotated_types.Ge``) so constraints are still enforced."""
    if typing.get_origin(annotation) is typing.Annotated:
        base, *extras = typing.get_args(annotation)
        marker = next((e for e in extras if isinstance(e, Param)), None)
        others = tuple(e for e in extras if not isinstance(e, Param))
        if others:
            metadata = (base, *others)
            return typing.Annotated[metadata], marker
        return base, marker
    return annotation, None


def _is_request_type(annotation: Any) -> bool:
    return inspect.isclass(annotation) and issubclass(annotation, Request)


def build_binding_plan(
    handler: Callable[..., Any],
    path: str,
    request_model: Any | None,
) -> tuple[ParamSpec, ...]:
    signature = inspect.signature(handler)
    hints = _resolve_hints(handler)
    path_names = set(path_parameter_names(path))
    specs: list[ParamSpec] = []
    body_bound = False
    where = f"{getattr(handler, '__qualname__', handler)!s} ({path})"

    def fail(msg: str) -> typing.NoReturn:
        raise RouteConfigurationError(f"{where}: {msg}", code="invalid_signature")

    for name, param in signature.parameters.items():
        if param.kind is inspect.Parameter.VAR_POSITIONAL:
            continue
        if param.kind is inspect.Parameter.VAR_KEYWORD:
            specs.append(ParamSpec(name, "path_kwargs", name, Any, REQUIRED))
            continue
        if param.kind is inspect.Parameter.POSITIONAL_ONLY:
            fail(f"positional-only parameter {name!r} is not supported")

        raw_annotation = hints.get(name, param.annotation)
        if isinstance(raw_annotation, str):
            fail(f"could not resolve annotation {raw_annotation!r} for parameter {name!r}")
        annotation, marker = _split_annotated(_unwrap_optional(raw_annotation))

        default = param.default
        if isinstance(default, Param):
            marker = marker or default
            default = default.default
        elif marker is not None and default is inspect.Parameter.empty:
            default = marker.default
        if default is inspect.Parameter.empty:
            default = REQUIRED

        if _is_request_type(annotation) or (
            name == "request" and annotation is inspect.Parameter.empty and marker is None
        ):
            specs.append(ParamSpec(name, "request", name, Request, REQUIRED))
            continue

        if marker is not None:
            kind = marker.kind
        elif name in path_names:
            kind = "path"
        elif is_pydantic_model(annotation) or (
            request_model is not None
            and (
                annotation is request_model
                or (name == "body" and annotation is inspect.Parameter.empty)
            )
        ):
            kind = "body"
        else:
            kind = "query"

        if kind == "body":
            if body_bound:
                fail("only one request-body parameter is allowed")
            body_bound = True
            body_type = annotation
            if body_type is inspect.Parameter.empty and request_model is not None:
                body_type = request_model
            specs.append(ParamSpec(name, "body", name, body_type, default, marker=marker))
            continue

        if kind == "path" and name not in path_names and (marker is None or marker.alias is None):
            fail(f"path parameter {name!r} does not appear in the route path")

        alias = marker.alias if marker is not None and marker.alias else name
        if kind == "header" and not (marker is not None and marker.alias):
            alias = name.replace("_", "-")
        if kind == "path" and alias not in path_names:
            fail(f"path parameter alias {alias!r} does not appear in the route path")

        try:
            coerce, is_seq = build_coercer(annotation)
        except TypeError as exc:
            fail(str(exc))
        if kind == "path" and is_seq:
            fail(f"path parameter {name!r} cannot be a sequence")
        if kind == "path":
            default = REQUIRED  # path params are always present when the route matches
        specs.append(ParamSpec(name, kind, alias, annotation, default, coerce, is_seq, marker))

    return tuple(specs)


@dataclass(slots=True, eq=False)
class Route:
    """A registered endpoint. The same object drives routing, dispatch and OpenAPI."""

    method: str
    path: str
    handler: Callable[..., Any]
    summary: str | None = None
    description: str | None = None
    tags: Sequence[str] = ()
    status_code: int | None = None
    request_model: Any = None
    response_model: Any = None
    responses: Mapping[int | str, Any] = field(default_factory=dict)
    operation_id: str | None = None
    deprecated: bool = False
    include_in_schema: bool = True
    auth: AuthProvider | None = None
    public: bool = False
    authorize: Callable[[Request], bool] | None = None
    openapi_extra: Mapping[str, Any] = field(default_factory=dict)
    route_id: int = -1
    params: tuple[ParamSpec, ...] = ()
    is_async: bool = False

    def __post_init__(self) -> None:
        self.method = self.method.upper()
        if self.method not in HTTP_METHODS:
            raise RouteConfigurationError(
                f"unsupported HTTP method {self.method!r}", code="invalid_method"
            )
        self.tags = tuple(self.tags)
        self.params = build_binding_plan(self.handler, self.path, self.request_model)
        target = inspect.unwrap(self.handler)
        self.is_async = inspect.iscoroutinefunction(target)
        if self.summary is None or self.description is None:
            doc = inspect.getdoc(self.handler) or ""
            first, _, rest = doc.partition("\n")
            if self.summary is None and first:
                self.summary = first.strip()
            if self.description is None and rest.strip():
                self.description = rest.strip()

    @property
    def name(self) -> str:
        return getattr(self.handler, "__name__", "handler")

    def copy_with(
        self, *, path: str, tags: Sequence[str], auth: AuthProvider | None, public: bool
    ) -> Route:
        return Route(
            method=self.method,
            path=path,
            handler=self.handler,
            summary=self.summary,
            description=self.description,
            tags=tags,
            status_code=self.status_code,
            request_model=self.request_model,
            response_model=self.response_model,
            responses=self.responses,
            operation_id=self.operation_id,
            deprecated=self.deprecated,
            include_in_schema=self.include_in_schema,
            auth=auth,
            public=public,
            authorize=self.authorize,
            openapi_extra=self.openapi_extra,
        )

    def __repr__(self) -> str:
        return f"<Route {self.method} {self.path} -> {self.name}>"
