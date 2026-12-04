"""Environment-based configuration.

=============================  ============================================
Variable                       Effect
=============================  ============================================
``LAMBROUTE_DEBUG``          ``true`` adds exception type/message to 500
                               bodies (never tracebacks). Default ``false``.
``LAMBROUTE_DOCS_ENABLED``   ``false`` disables /docs, /redoc and
                               /openapi.json regardless of code settings.
``LAMBROUTE_ENGINE``         ``auto`` | ``native`` | ``python``.
=============================  ============================================

Explicit constructor arguments take precedence over the environment, except
``LAMBROUTE_DOCS_ENABLED=false``, which always wins so documentation can be
switched off in production without a code change.
"""

from __future__ import annotations

import os

__all__ = ["env_flag"]

_TRUTHY = {"1", "true", "yes", "on"}
_FALSY = {"0", "false", "no", "off"}


def env_flag(name: str, default: bool | None = None) -> bool | None:
    value = os.environ.get(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in _TRUTHY:
        return True
    if normalized in _FALSY:
        return False
    return default
