"""Routing-engine selection (Factory) and the engine contract.

``LAMBROUTE_ENGINE`` controls the choice:

* ``auto`` (default) - native Rust engine, pure-Python fallback if unavailable
* ``native``         - require the Rust engine; raise a clear ImportError otherwise
* ``python``         - force the pure-Python engine
"""

from __future__ import annotations

import logging
import os
import platform
import sys
from typing import Any, Protocol

from ..exceptions import RouteConfigurationError
from ._pyengine import PyRouteDefinitionError, PyRouter

__all__ = [
    "ENGINE_NAME",
    "NATIVE_AVAILABLE",
    "RoutingEngine",
    "create_engine",
    "native_import_error",
]

logger = logging.getLogger("lambroute")

try:
    from .. import _native  # type: ignore[attr-defined]

    NATIVE_AVAILABLE = True
    _NATIVE_IMPORT_ERROR: ImportError | None = None
except ImportError as _exc:  # pragma: no cover - depends on the installed wheel
    _native = None
    NATIVE_AVAILABLE = False
    _NATIVE_IMPORT_ERROR = _exc


class RoutingEngine(Protocol):
    """Contract shared by the native and pure-Python engines.

    ``match_route`` returns ``(route_id, params)`` on a match,
    ``(None, allowed_methods)`` on 405 and ``(None, ())`` on 404.
    """

    strict_slashes: bool

    def add(self, method: str, path: str, route_id: int) -> None: ...
    def match_route(self, method: str, path: str) -> tuple[Any, Any]: ...
    def normalize(self, path: str) -> str: ...
    def __len__(self) -> int: ...


def native_import_error() -> ImportError | None:
    return _NATIVE_IMPORT_ERROR


class _CheckedEngine:
    """Translates engine-specific definition errors into RouteConfigurationError.

    Only ``add`` is wrapped; ``match_route`` is bound directly for zero overhead.
    """

    __slots__ = ("_engine", "_error_type", "match_route", "name", "normalize", "strict_slashes")

    def __init__(self, engine: Any, name: str, error_type: type[Exception]) -> None:
        self._engine = engine
        self.name = name
        self.strict_slashes: bool = engine.strict_slashes
        self.match_route = engine.match_route
        self.normalize = engine.normalize
        self._error_type = error_type

    def add(self, method: str, path: str, route_id: int) -> None:
        try:
            self._engine.add(method, path, route_id)
        except self._error_type as exc:
            code, message = exc.args if len(exc.args) == 2 else ("invalid_route", str(exc))
            raise RouteConfigurationError(message, code=code) from None

    def __len__(self) -> int:
        return len(self._engine)

    def __repr__(self) -> str:
        return f"<RoutingEngine {self.name} routes={len(self)}>"


def _requested_engine() -> str:
    value = os.environ.get("LAMBROUTE_ENGINE", "auto").strip().lower()
    if value not in {"auto", "native", "python"}:
        raise ValueError("LAMBROUTE_ENGINE must be one of: auto, native, python")
    return value


def _native_missing_message() -> str:
    return (
        "lambroute's native routing engine could not be loaded "
        f"({_NATIVE_IMPORT_ERROR}). No compatible wheel appears to be installed for "
        f"{platform.system()} {platform.machine()} / Python {sys.version_info[0]}."
        f"{sys.version_info[1]}. For AWS Lambda, build your deployment package with "
        "`pip install --platform manylinux2014_x86_64 (or manylinux2014_aarch64) "
        "--only-binary=:all: lambroute`, matching your function's architecture. "
        "Set LAMBROUTE_ENGINE=python to use the pure-Python engine instead."
    )


def create_engine(strict_slashes: bool = False, engine: str | None = None) -> _CheckedEngine:
    """Create a routing engine. ``engine`` overrides ``LAMBROUTE_ENGINE``."""
    choice = (engine or _requested_engine()).lower()
    if choice in {"auto", "native"} and NATIVE_AVAILABLE:
        assert _native is not None
        return _CheckedEngine(
            _native.NativeRouter(strict_slashes), "native", _native.RouteDefinitionError
        )
    if choice == "native":
        raise ImportError(_native_missing_message())
    if choice == "auto":
        logger.warning("lambroute: native engine unavailable, using pure-Python routing")
    return _CheckedEngine(PyRouter(strict_slashes), "python", PyRouteDefinitionError)


ENGINE_NAME: str = "native" if NATIVE_AVAILABLE else "python"
