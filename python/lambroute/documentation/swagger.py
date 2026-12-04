"""Swagger UI and ReDoc pages.

Assets are loaded from a CDN (configurable), so the package ships no
JavaScript and adds nothing to the Lambda bundle. Point ``cdn_url`` at a
self-hosted copy for air-gapped or strict-CSP environments.
"""

from __future__ import annotations

import html
import json
from typing import Any

__all__ = ["DEFAULT_REDOC_JS", "DEFAULT_SWAGGER_CDN", "redoc_html", "swagger_html"]

DEFAULT_SWAGGER_CDN = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5"
DEFAULT_REDOC_JS = "https://cdn.jsdelivr.net/npm/redoc@2/bundles/redoc.standalone.js"


def _script_json(value: Any) -> str:
    """JSON safe for embedding inside a <script> element."""
    return (
        json.dumps(value)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace(chr(0x2028), "\\u2028")
        .replace(chr(0x2029), "\\u2029")
    )


def swagger_html(
    *,
    title: str,
    openapi_url: str,
    cdn_url: str = DEFAULT_SWAGGER_CDN,
    ui_parameters: dict[str, Any] | None = None,
) -> str:
    cdn = html.escape(cdn_url.rstrip("/"), quote=True)
    config = {
        "url": openapi_url,
        "dom_id": "#swagger-ui",
        "deepLinking": True,
        "persistAuthorization": False,
        "displayRequestDuration": True,
        **(ui_parameters or {}),
    }
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} - Swagger UI</title>
<link rel="stylesheet" href="{cdn}/swagger-ui.css">
</head>
<body>
<div id="swagger-ui"></div>
<script src="{cdn}/swagger-ui-bundle.js" crossorigin="anonymous"></script>
<script>
window.ui = SwaggerUIBundle(Object.assign({_script_json(config)}, {{
  presets: [SwaggerUIBundle.presets.apis],
  layout: "BaseLayout"
}}));
</script>
</body>
</html>"""


def redoc_html(*, title: str, openapi_url: str, js_url: str = DEFAULT_REDOC_JS) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} - ReDoc</title>
<style>body {{ margin: 0; padding: 0; }}</style>
</head>
<body>
<redoc spec-url="{html.escape(openapi_url, quote=True)}"></redoc>
<script src="{html.escape(js_url, quote=True)}" crossorigin="anonymous"></script>
</body>
</html>"""
