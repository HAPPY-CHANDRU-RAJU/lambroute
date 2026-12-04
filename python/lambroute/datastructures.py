"""Immutable, case-aware multi-value mappings used by :class:`Request`."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import TypeVar, overload

_T = TypeVar("_T")

__all__ = ["Headers", "QueryParams"]


class _MultiDict(Mapping[str, str]):
    """Read-only multi-value mapping. ``m[key]`` and ``get`` return the last value."""

    __slots__ = ("_data",)

    def __init__(self, items: Iterable[tuple[str, str]] = ()) -> None:
        data: dict[str, list[str]] = {}
        for key, value in items:
            data.setdefault(self._key(key), []).append(value)
        self._data = data

    @staticmethod
    def _key(key: str) -> str:
        return key

    def __getitem__(self, key: str) -> str:
        return self._data[self._key(key)][-1]

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and self._key(key) in self._data

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    @overload  # type: ignore[override]
    def get(self, key: str, /) -> str | None: ...
    @overload
    def get(self, key: str, default: str, /) -> str: ...
    @overload
    def get(self, key: str, default: _T, /) -> str | _T: ...

    def get(self, key: str, default: object = None, /) -> object:
        values = self._data.get(self._key(key))
        return values[-1] if values else default

    def get_all(self, key: str) -> list[str]:
        """Every value for ``key`` in the order received (empty list if absent)."""
        return list(self._data.get(self._key(key), ()))

    def multi_items(self) -> list[tuple[str, str]]:
        return [(k, v) for k, values in self._data.items() for v in values]

    def to_dict(self) -> dict[str, str]:
        return {k: v[-1] for k, v in self._data.items()}

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.multi_items()!r})"

    def __eq__(self, other: object) -> bool:
        if isinstance(other, _MultiDict):
            return self._data == other._data
        if isinstance(other, Mapping):
            return self.to_dict() == dict(other)
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]


class QueryParams(_MultiDict):
    """Query string parameters. Keys are case-sensitive."""

    __slots__ = ()


class Headers(_MultiDict):
    """HTTP headers. Keys are case-insensitive and stored lower-cased."""

    __slots__ = ()

    @staticmethod
    def _key(key: str) -> str:
        return key.lower()
