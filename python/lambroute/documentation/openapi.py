"""OpenAPI 3.1 generation from the route registry (single source of truth)."""

from __future__ import annotations

import datetime as _dt
import decimal
import enum
import inspect
import re
import types
import typing
import uuid
from collections.abc import Iterable, Mapping, Sequence
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from ..params import REQUIRED
from ..validation import PYDANTIC_AVAILABLE, is_pydantic_model, model_json_schema

if TYPE_CHECKING:
    from ..auth import AuthProvider
    from ..routing.route import ParamSpec, Route

__all__ = ["OpenAPIGenerator"]

_REF = "#/components/schemas/{model}"
_GREEDY = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\+\}")
_SIMPLE: dict[Any, dict[str, Any]] = {
    str: {"type": "string"},
    int: {"type": "integer"},
    float: {"type": "number"},
    bool: {"type": "boolean"},
    decimal.Decimal: {"type": "string", "format": "decimal"},
    uuid.UUID: {"type": "string", "format": "uuid"},
    _dt.datetime: {"type": "string", "format": "date-time"},
    _dt.date: {"type": "string", "format": "date"},
    _dt.time: {"type": "string", "format": "time"},
    dict: {"type": "object"},
    list: {"type": "array"},
}


class _SchemaBuilder:
    def __init__(self) -> None:
        self.components: dict[str, Any] = {}

    def schema_for(self, tp: Any) -> dict[str, Any]:
        if tp is inspect.Parameter.empty or tp is Any or tp is None:
            return {}
        if tp in _SIMPLE:
            return dict(_SIMPLE[tp])
        if inspect.isclass(tp) and issubclass(tp, enum.Enum):
            return {"enum": [m.value for m in tp]}
        origin, args = typing.get_origin(tp), typing.get_args(tp)
        if origin is typing.Annotated:
            return self.schema_for(args[0])
        if origin is typing.Literal:
            return {"enum": list(args)}
        if origin is typing.Union or origin is types.UnionType:
            non_none = [a for a in args if a is not type(None)]
            if len(non_none) == 1:
                return self.schema_for(non_none[0])
            return {"anyOf": [self.schema_for(a) for a in non_none]}
        if origin in (list, tuple, set, frozenset):
            item_args = [a for a in args if a is not Ellipsis]
            schema: dict[str, Any] = {"type": "array"}
            if item_args:
                schema["items"] = self.schema_for(item_args[0])
            if origin in (set, frozenset):
                schema["uniqueItems"] = True
            return schema
        if PYDANTIC_AVAILABLE:
            return self._pydantic_schema(tp)
        return {}

    def _pydantic_schema(self, tp: Any) -> dict[str, Any]:
        try:
            schema = model_json_schema(tp, _REF)
        except Exception:  # unsupported type for schema generation
            return {}
        for name, definition in schema.pop("$defs", {}).items():
            self.components.setdefault(name, definition)
        if is_pydantic_model(tp):
            name = tp.__name__
            self.components[name] = schema
            return {"$ref": _REF.format(model=name)}
        return schema


def _status_description(status: int | str) -> str:
    try:
        return HTTPStatus(int(status)).phrase
    except ValueError:
        return "Response"


class OpenAPIGenerator:
    """Builds an OpenAPI document from routes. Pure function of its inputs."""

    def __init__(
        self,
        *,
        title: str,
        version: str,
        description: str | None = None,
        openapi_version: str = "3.1.0",
        servers: Sequence[Mapping[str, Any]] = (),
        tags: Sequence[Mapping[str, Any]] = (),
        contact: Mapping[str, Any] | None = None,
        license_info: Mapping[str, Any] | None = None,
        terms_of_service: str | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> None:
        self.title = title
        self.version = version
        self.description = description
        self.openapi_version = openapi_version
        self.servers = [dict(s) for s in servers]
        self.tags = [dict(t) for t in tags]
        self.contact = contact
        self.license_info = license_info
        self.terms_of_service = terms_of_service
        self.extra = dict(extra or {})

    def generate(
        self, routes: Iterable[Route], default_auth: AuthProvider | None
    ) -> dict[str, Any]:
        builder = _SchemaBuilder()
        paths: dict[str, dict[str, Any]] = {}
        schemes: dict[str, Any] = {}
        used_ids: set[str] = set()

        for route in routes:
            if not route.include_in_schema:
                continue
            provider = None if route.public else (route.auth or default_auth)
            if provider is not None:
                schemes[provider.scheme_name] = provider.openapi_scheme()
            op = self._operation(route, builder, provider, used_ids)
            paths.setdefault(_GREEDY.sub(r"{\1}", route.path), {})[route.method.lower()] = op

        info: dict[str, Any] = {"title": self.title, "version": self.version}
        if self.description:
            info["description"] = self.description
        if self.contact:
            info["contact"] = dict(self.contact)
        if self.license_info:
            info["license"] = dict(self.license_info)
        if self.terms_of_service:
            info["termsOfService"] = self.terms_of_service

        doc: dict[str, Any] = {"openapi": self.openapi_version, "info": info, "paths": paths}
        if self.servers:
            doc["servers"] = self.servers
        if self.tags:
            doc["tags"] = self.tags
        components: dict[str, Any] = {}
        if builder.components:
            components["schemas"] = dict(sorted(builder.components.items()))
        if schemes:
            components["securitySchemes"] = schemes
        if components:
            doc["components"] = components
        doc.update(self.extra)
        return doc

    def _parameter(self, spec: ParamSpec, builder: _SchemaBuilder) -> dict[str, Any] | None:
        marker = spec.marker
        if marker is not None and not marker.include_in_schema:
            return None
        schema = builder.schema_for(spec.annotation)
        if spec.kind != "path" and spec.default is not REQUIRED and spec.default is not None:
            default = spec.default.value if isinstance(spec.default, enum.Enum) else spec.default
            if isinstance(default, str | int | float | bool | list):
                schema["default"] = default
        param: dict[str, Any] = {
            "name": spec.alias,
            "in": spec.kind,
            "required": spec.kind == "path" or spec.required,
            "schema": schema,
        }
        if marker is not None:
            if marker.description:
                param["description"] = marker.description
            if marker.example is not None:
                param["example"] = marker.example
            if marker.deprecated:
                param["deprecated"] = True
        if spec.is_sequence and spec.kind == "query":
            param["style"], param["explode"] = "form", True
        return param

    def _operation(
        self,
        route: Route,
        builder: _SchemaBuilder,
        provider: AuthProvider | None,
        used_ids: set[str],
    ) -> dict[str, Any]:
        op: dict[str, Any] = {}
        if route.tags:
            op["tags"] = list(route.tags)
        if route.summary:
            op["summary"] = route.summary
        if route.description:
            op["description"] = route.description

        op_id = route.operation_id or f"{route.name}_{route.method.lower()}"
        base, n = op_id, 2
        while op_id in used_ids:
            op_id, n = f"{base}_{n}", n + 1
        used_ids.add(op_id)
        op["operationId"] = op_id

        parameters: list[dict[str, Any]] = []
        documented_path = set()
        validates = False
        for spec in route.params:
            if spec.kind in {"path", "query", "header"}:
                p = self._parameter(spec, builder)
                if p is not None:
                    parameters.append(p)
                    if spec.kind == "path":
                        documented_path.add(spec.alias)
                validates = (
                    validates
                    or spec.annotation not in (str, inspect.Parameter.empty)
                    or spec.required
                )
            elif spec.kind == "body":
                validates = True
                media = getattr(spec.marker, "media_type", "application/json")
                op["requestBody"] = {
                    "required": spec.required,
                    "content": {media: {"schema": builder.schema_for(spec.annotation)}},
                }
        from ..routing.route import path_parameter_names

        for name in path_parameter_names(route.path):
            if name not in documented_path:
                parameters.append(
                    {"name": name, "in": "path", "required": True, "schema": {"type": "string"}}
                )
        if parameters:
            op["parameters"] = parameters
        if route.request_model is not None and "requestBody" not in op:
            validates = True
            op["requestBody"] = {
                "required": True,
                "content": {
                    "application/json": {"schema": builder.schema_for(route.request_model)}
                },
            }

        status = str(route.status_code or 200)
        success: dict[str, Any] = {"description": _status_description(status)}
        if status != "204":
            success["content"] = {
                "application/json": {"schema": builder.schema_for(route.response_model)}
            }
        responses: dict[str, Any] = {status: success}
        if validates:
            responses["422"] = {"description": "Validation Error"}
        if provider is not None:
            responses["401"] = {"description": "Unauthorized"}
            op["security"] = [{provider.scheme_name: []}]
        if route.authorize is not None:
            responses["403"] = {"description": "Forbidden"}
        for code, value in route.responses.items():
            if isinstance(value, str):
                responses[str(code)] = {"description": value}
            elif isinstance(value, Mapping):
                entry = dict(value)
                model = entry.pop("model", None)
                entry.setdefault("description", _status_description(code))
                if model is not None:
                    entry["content"] = {"application/json": {"schema": builder.schema_for(model)}}
                responses[str(code)] = entry
        op["responses"] = responses
        if route.deprecated:
            op["deprecated"] = True
        op.update(route.openapi_extra)
        return op
