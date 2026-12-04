"""Pure-Python reference routing engine.

Behaviourally identical to the Rust ``NativeRouter`` (the test suite runs
against both). Used as a fallback when the native extension is unavailable
and as the baseline for benchmarks.
"""

from __future__ import annotations

import re
from typing import Any

__all__ = ["PyRouteDefinitionError", "PyRouter"]

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_BAD_CHARS = re.compile(r"[ ?#\x00-\x1f\x7f-\x9f]")


class PyRouteDefinitionError(ValueError):
    """Mirror of ``_native.RouteDefinitionError``: ``args == (code, message)``."""


def _normalize(path: str, strict_slashes: bool) -> str:
    had_trailing = len(path) > 1 and path.endswith("/")
    parts = [p for p in path.split("/") if p]
    out = "/" + "/".join(parts)
    if strict_slashes and had_trailing and out != "/":
        out += "/"
    return out


def _split(path: str) -> list[str]:
    trimmed = path[1:] if path.startswith("/") else path
    return trimmed.split("/") if trimmed else []


class _Node:
    __slots__ = ("greedy", "handlers", "param", "statics")

    def __init__(self) -> None:
        self.statics: dict[str, _Node] = {}
        self.param: tuple[str, _Node] | None = None
        self.greedy: tuple[str, _Node] | None = None
        self.handlers: dict[str, int] = {}

    def lookup(self, method: str) -> int | None:
        found = self.handlers.get(method)
        if found is None and method == "HEAD":
            found = self.handlers.get("GET")
        return found


class PyRouter:
    __slots__ = ("_len", "_root", "strict_slashes")

    def __init__(self, strict_slashes: bool = False) -> None:
        self.strict_slashes = strict_slashes
        self._root = _Node()
        self._len = 0

    def __len__(self) -> int:
        return self._len

    def __repr__(self) -> str:
        return f"PyRouter(routes={self._len}, strict_slashes={self.strict_slashes})"

    def normalize(self, path: str) -> str:
        return _normalize(path, self.strict_slashes)

    @staticmethod
    def _err(code: str, message: str) -> PyRouteDefinitionError:
        return PyRouteDefinitionError(code, message)

    def _parse(self, path: str) -> list[tuple[str, str]]:
        def invalid(reason: str) -> PyRouteDefinitionError:
            return self._err("invalid_path", f"invalid route path {path!r}: {reason}")

        if not path:
            raise invalid("path must not be empty")
        if _BAD_CHARS.search(path):
            raise invalid("path contains whitespace, control, '?' or '#' characters")
        raw = _split(_normalize(path, self.strict_slashes))
        segments: list[tuple[str, str]] = []
        seen: set[str] = set()
        for i, seg in enumerate(raw):
            opens, closes = seg.count("{"), seg.count("}")
            if opens == 0 and closes == 0:
                segments.append(("static", seg))
                continue
            if opens != 1 or closes != 1 or not seg.startswith("{") or not seg.endswith("}"):
                raise invalid("parameters must occupy a whole segment, e.g. '/items/{item_id}'")
            inner = seg[1:-1]
            greedy = inner.endswith("+")
            name = inner[:-1] if greedy else inner
            if not _IDENT.match(name) or not name.isascii():
                raise invalid(f"parameter name {name!r} is not a valid identifier")
            if name in seen:
                raise invalid(f"parameter {name!r} appears more than once")
            seen.add(name)
            if greedy:
                if i != len(raw) - 1:
                    raise invalid("greedy parameter '{name+}' must be the last segment")
                segments.append(("greedy", name))
            else:
                segments.append(("param", name))
        return segments

    def add(self, method: str, path: str, route_id: int) -> None:
        if not (
            0 < len(method) <= 32 and method.isascii() and method.isalpha() and method.isupper()
        ):
            raise self._err("invalid_method", f"invalid HTTP method {method!r}")
        node = self._root
        for kind, text in self._parse(path):
            if kind == "static":
                node = node.statics.setdefault(text, _Node())
            else:
                attr = "param" if kind == "param" else "greedy"
                slot = getattr(node, attr)
                if slot is None:
                    slot = (text, _Node())
                    setattr(node, attr, slot)
                elif slot[0] != text:
                    suffix = "" if kind == "param" else "+"
                    raise self._err(
                        "conflicting_parameter",
                        f"conflicting path parameter in {path!r}: {{{text}{suffix}}} conflicts "
                        f"with existing {{{slot[0]}{suffix}}} at the same position",
                    )
                node = slot[1]
        if method in node.handlers:
            raise self._err(
                "duplicate_route", f"duplicate route: {method} {path} is already registered"
            )
        node.handlers[method] = route_id
        self._len += 1

    def match_route(self, method: str, path: str) -> tuple[Any, Any]:
        segments = _split(_normalize(path, self.strict_slashes))
        params: dict[str, str] = {}
        allowed: list[str] = []
        found = self._walk(self._root, segments, 0, method, params, allowed)
        if found is not None:
            return found, params
        return None, tuple(sorted(set(allowed)))

    @staticmethod
    def _terminal(node: _Node, method: str, allowed: list[str]) -> int | None:
        if not node.handlers:
            return None
        found = node.lookup(method)
        if found is None:
            allowed.extend(node.handlers)
        return found

    def _walk(
        self,
        node: _Node,
        segs: list[str],
        idx: int,
        method: str,
        params: dict[str, str],
        allowed: list[str],
    ) -> int | None:
        if idx == len(segs):
            return self._terminal(node, method, allowed)
        seg = segs[idx]
        child = node.statics.get(seg)
        if child is not None:
            found = self._walk(child, segs, idx + 1, method, params, allowed)
            if found is not None:
                return found
        if seg:
            if node.param is not None:
                name, child = node.param
                params[name] = seg
                found = self._walk(child, segs, idx + 1, method, params, allowed)
                if found is not None:
                    return found
                del params[name]
            if node.greedy is not None:
                name, child = node.greedy
                found = self._terminal(child, method, allowed)
                if found is not None:
                    params[name] = "/".join(segs[idx:])
                    return found
        return None
