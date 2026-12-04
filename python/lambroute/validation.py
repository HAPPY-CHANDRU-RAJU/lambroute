"""Optional Pydantic v2 integration and dependency-free scalar coercion.

Pydantic is imported lazily and only if installed (``pip install
"lambroute[validation]"``). Without it, query/path/header parameters with
simple annotations (str, int, float, bool, Decimal, UUID, date/datetime,
Enum, Literal, Optional, list/tuple/set of those) are still coerced and
validated; Pydantic models and other complex annotations require Pydantic.
"""

from __future__ import annotations

import datetime as _dt
import decimal
import enum
import functools
import importlib.util
import inspect
import math
import types
import typing
import uuid
from collections.abc import Callable
from typing import Any

__all__ = [
    "PYDANTIC_AVAILABLE",
    "ValidationFailure",
    "build_coercer",
    "dump_model",
    "is_pydantic_instance",
    "is_pydantic_model",
    "model_json_schema",
    "require_pydantic",
    "validate_with",
]

PYDANTIC_AVAILABLE: bool = importlib.util.find_spec("pydantic") is not None

_TRUE = frozenset({"true", "1", "yes", "on", "t", "y"})
_FALSE = frozenset({"false", "0", "no", "off", "f", "n"})
_NoneType = type(None)


class ValidationFailure(Exception):
    """Internal: carries normalized error dicts (``loc`` is relative)."""

    def __init__(self, errors: list[dict[str, Any]]) -> None:
        super().__init__(errors)
        self.errors = errors


@functools.lru_cache(maxsize=1)
def _pydantic() -> Any:
    import pydantic

    return pydantic


def require_pydantic(feature: str) -> None:
    if not PYDANTIC_AVAILABLE:
        raise ImportError(
            f"{feature} requires Pydantic v2. Install it with: pip install 'lambroute[validation]'"
        )


def is_pydantic_model(tp: Any) -> bool:
    if not PYDANTIC_AVAILABLE or not inspect.isclass(tp):
        return False
    return issubclass(tp, _pydantic().BaseModel)


def is_pydantic_instance(obj: Any) -> bool:
    if not PYDANTIC_AVAILABLE:
        return False
    return isinstance(obj, _pydantic().BaseModel)


def dump_model(obj: Any) -> Any:
    return obj.model_dump(mode="json", by_alias=True)


@functools.lru_cache(maxsize=512)
def _type_adapter(tp: Any) -> Any:
    return _pydantic().TypeAdapter(tp)


def _normalize_pydantic_errors(exc: Any) -> list[dict[str, Any]]:
    return [
        {"loc": list(err.get("loc", ())), "msg": err.get("msg", ""), "type": err.get("type", "")}
        for err in exc.errors(include_url=False, include_context=False, include_input=False)
    ]


def validate_with(tp: Any, value: Any, *, from_json: bytes | None = None) -> Any:
    """Validate ``value`` (or raw JSON bytes) against ``tp`` using Pydantic."""
    require_pydantic("Model validation")
    adapter = _type_adapter(tp)
    try:
        if from_json is not None:
            return adapter.validate_json(from_json)
        return adapter.validate_python(value)
    except _pydantic().ValidationError as exc:
        raise ValidationFailure(_normalize_pydantic_errors(exc)) from None


def model_json_schema(tp: Any, ref_template: str) -> dict[str, Any]:
    require_pydantic("OpenAPI schema generation for models")
    schema: dict[str, Any] = _type_adapter(tp).json_schema(
        ref_template=ref_template, mode="validation"
    )
    return schema


# --------------------------------------------------------------------------
# Scalar coercion (no Pydantic required)
# --------------------------------------------------------------------------

Coercer = Callable[[Any], Any]


def _fail(msg: str, kind: str) -> typing.NoReturn:
    raise ValidationFailure([{"loc": [], "msg": msg, "type": kind}])


def _to_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    _fail("Input should be a valid boolean", "bool_parsing")


def _to_int(v: Any) -> int:
    if isinstance(v, bool):
        _fail("Input should be a valid integer", "int_parsing")
    if isinstance(v, int):
        return v
    try:
        return int(str(v).strip())
    except ValueError:
        _fail("Input should be a valid integer", "int_parsing")


def _to_float(v: Any) -> float:
    try:
        result = float(str(v).strip())
    except ValueError:
        _fail("Input should be a valid number", "float_parsing")
    if not math.isfinite(result):
        _fail("Input should be a finite number", "finite_number")
    return result


def _to_decimal(v: Any) -> decimal.Decimal:
    try:
        result = decimal.Decimal(str(v).strip())
    except decimal.InvalidOperation:
        _fail("Input should be a valid decimal", "decimal_parsing")
    if not result.is_finite():
        _fail("Input should be a finite number", "finite_number")
    return result


def _to_uuid(v: Any) -> uuid.UUID:
    try:
        return uuid.UUID(str(v))
    except ValueError:
        _fail("Input should be a valid UUID", "uuid_parsing")


def _iso(kind: type[Any], label: str) -> Coercer:
    def parse(v: Any) -> Any:
        try:
            return kind.fromisoformat(str(v).replace("Z", "+00:00"))
        except ValueError:
            _fail(f"Input should be a valid {label}", f"{label}_parsing")

    return parse


def _to_str(v: Any) -> str:
    return v if isinstance(v, str) else str(v)


_SCALARS: dict[Any, Coercer] = {
    str: _to_str,
    int: _to_int,
    float: _to_float,
    bool: _to_bool,
    decimal.Decimal: _to_decimal,
    uuid.UUID: _to_uuid,
    _dt.datetime: _iso(_dt.datetime, "datetime"),
    _dt.date: _iso(_dt.date, "date"),
    _dt.time: _iso(_dt.time, "time"),
}


def _is_union(origin: Any) -> bool:
    return origin is typing.Union or origin is types.UnionType


def _builtin_coercer(tp: Any) -> tuple[Coercer, bool] | None:
    """Return ``(coercer, is_sequence)`` or ``None`` if the type is unsupported."""
    if tp is inspect.Parameter.empty or tp is Any or tp is str:
        return _to_str, False
    if tp in _SCALARS:
        return _SCALARS[tp], False
    if inspect.isclass(tp) and issubclass(tp, enum.Enum):
        enum_type = tp

        def to_enum(v: Any) -> Any:
            try:
                return enum_type(v)
            except ValueError:
                # Allow int-valued enums from string input.
                for member in enum_type:
                    if str(member.value) == str(v):
                        return member
                allowed = ", ".join(repr(m.value) for m in enum_type)
                _fail(f"Input should be one of {allowed}", "enum")

        return to_enum, False

    origin = typing.get_origin(tp)
    args = typing.get_args(tp)
    if origin is typing.Annotated:
        # Metadata such as annotated_types.Ge(1) must be enforced: use Pydantic.
        return None
    if origin is typing.Literal:
        literal_values = args

        def to_literal(v: Any) -> Any:
            for option in literal_values:
                if v == option or str(option) == str(v):
                    return option
            _fail(f"Input should be one of {', '.join(map(repr, literal_values))}", "literal_error")

        return to_literal, False
    if _is_union(origin):
        non_none = [a for a in args if a is not _NoneType]
        if len(non_none) == 1:
            return _builtin_coercer(non_none[0])
        return None
    if origin in (list, tuple, set, frozenset) or tp in (list, tuple, set, frozenset):
        container = origin or tp
        item_args = [a for a in args if a is not Ellipsis]
        item = _builtin_coercer(item_args[0] if item_args else str)
        if item is None or item[1]:
            return None
        item_coerce = item[0]

        def to_seq(values: Any) -> Any:
            if not isinstance(values, list | tuple):
                values = [values]
            out: list[Any] = []
            errors: list[dict[str, Any]] = []
            for i, raw in enumerate(values):
                try:
                    out.append(item_coerce(raw))
                except ValidationFailure as exc:
                    errors.extend({**e, "loc": [i, *e["loc"]]} for e in exc.errors)
            if errors:
                raise ValidationFailure(errors)
            return container(out)

        return to_seq, True
    return None


def build_coercer(tp: Any) -> tuple[Coercer, bool]:
    """Build a coercer for a parameter annotation.

    Returns ``(coerce, is_sequence)``. ``is_sequence`` means the parameter
    receives every value of a multi-value query string / header.

    Raises:
        TypeError: the annotation needs Pydantic but Pydantic is not installed.
    """
    builtin = _builtin_coercer(tp)
    if builtin is not None:
        return builtin
    if not PYDANTIC_AVAILABLE:
        raise TypeError(
            f"Parameter annotation {tp!r} requires Pydantic. "
            "Install it with: pip install 'lambroute[validation]'"
        )
    inner = tp
    while typing.get_origin(inner) is typing.Annotated:
        inner = typing.get_args(inner)[0]
    if typing.get_origin(inner) in (typing.Union, types.UnionType):
        non_none = [a for a in typing.get_args(inner) if a is not _NoneType]
        inner = non_none[0] if len(non_none) == 1 else inner
    is_seq = typing.get_origin(inner) in (list, tuple, set, frozenset)
    return (lambda v: validate_with(tp, v)), is_seq
