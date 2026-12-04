from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import textwrap

import pytest
from pydantic import BaseModel

from lambroute import APIKeyAuth, Header, Query, Router
from lambroute.testing import TestClient


class Item(BaseModel):
    name: str
    price: float


class ItemOut(Item):
    id: int


# ------------------------------------------------------------------- openapi
def test_openapi_document(make_app) -> None:
    app = make_app(
        title="Shop",
        version="2.0.0",
        description="Shop API",
        swagger=True,
        auth=APIKeyAuth(keys=["k"]),
    )
    items = Router(prefix="/items", tags=["items"])

    @items.get("/{item_id}", response_model=ItemOut, responses={404: "Item not found"})
    def get_item(item_id: int, expand: bool = False, x_tenant: str = Header(description="Tenant")):
        """Get an item.

        Returns one item by id.
        """

    @items.post("/", response_model=ItemOut, status_code=201)
    def create_item(body: Item): ...

    @items.get("/", public=True)
    def list_items(
        limit: int = Query(20, description="Page size"), tags: list[str] | None = None
    ): ...

    app.include_router(items)
    doc = app.openapi()

    assert doc["openapi"] == "3.1.0"
    assert doc["info"] == {"title": "Shop", "version": "2.0.0", "description": "Shop API"}
    assert set(doc["paths"]) == {"/items/{item_id}", "/items"}  # docs routes excluded

    get_op = doc["paths"]["/items/{item_id}"]["get"]
    assert get_op["summary"] == "Get an item."
    assert get_op["description"] == "Returns one item by id."
    assert get_op["tags"] == ["items"]
    assert get_op["operationId"] == "get_item_get"
    params = {p["name"]: p for p in get_op["parameters"]}
    assert params["item_id"] == {
        "name": "item_id",
        "in": "path",
        "required": True,
        "schema": {"type": "integer"},
    }
    assert params["expand"]["schema"] == {"type": "boolean", "default": False}
    assert params["x-tenant"]["in"] == "header"
    assert params["x-tenant"]["description"] == "Tenant"
    assert get_op["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ItemOut"
    }
    assert get_op["responses"]["404"] == {"description": "Item not found"}
    assert get_op["security"] == [{"ApiKeyAuth": []}]
    assert "401" in get_op["responses"]

    post_op = doc["paths"]["/items"]["post"]
    assert post_op["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/Item"
    }
    assert "201" in post_op["responses"]
    assert "422" in post_op["responses"]

    list_op = doc["paths"]["/items"]["get"]
    assert "security" not in list_op
    tag_param = next(p for p in list_op["parameters"] if p["name"] == "tags")
    assert tag_param["schema"] == {"type": "array", "items": {"type": "string"}}

    assert set(doc["components"]["schemas"]) >= {"Item", "ItemOut"}
    assert doc["components"]["securitySchemes"]["ApiKeyAuth"] == {
        "type": "apiKey",
        "in": "header",
        "name": "X-API-Key",
    }
    json.dumps(doc)  # fully serializable


def test_openapi_cache_invalidates(app) -> None:
    @app.get("/a")
    def a():
        return 1

    first = app.openapi()
    assert app.openapi() is first

    @app.get("/b")
    def b():
        return 2

    assert "/b" in app.openapi()["paths"]


def test_docs_endpoints(make_app) -> None:
    app = make_app(title="Docs </script>", swagger=True)
    client = TestClient(app, stage="prod")
    r = client.get("/docs")
    assert r.status_code == 200
    assert r.header("content-type").startswith("text/html")
    assert '"url": "/prod/openapi.json"' in r.text
    assert '</script>"' not in r.text and "Docs &lt;/script&gt;" in r.text
    assert "/prod/openapi.json" in client.get("/redoc").text
    assert client.get("/openapi.json").json()["info"]["title"] == "Docs </script>"


def test_docs_disabled_by_default_and_env(make_app, monkeypatch: pytest.MonkeyPatch) -> None:
    assert TestClient(make_app()).get("/docs").status_code == 404
    monkeypatch.setenv("LAMBROUTE_DOCS_ENABLED", "false")
    assert TestClient(make_app(swagger=True)).get("/openapi.json").status_code == 404


def test_docs_protected(make_app) -> None:
    app = make_app(swagger=True, docs_auth=APIKeyAuth(keys=["docs-key"]), redoc_url=None)
    client = TestClient(app)
    assert client.get("/docs").status_code == 401
    assert client.get("/openapi.json", headers={"x-api-key": "docs-key"}).status_code == 200
    assert client.get("/redoc").status_code == 404


# --------------------------------------------------------------------- async
def test_async_handlers(app, client) -> None:
    @app.get("/sleep/{n}")
    async def sleepy(n: int):
        await asyncio.sleep(0)
        return {"n": n}

    @app.get("/loop")
    async def loop_id():
        return id(asyncio.get_running_loop())

    assert client.get("/sleep/3").json() == {"n": 3}
    # The event loop is reused across warm invocations.
    assert client.get("/loop").json() == client.get("/loop").json()


def test_async_handler_inside_running_loop(app) -> None:
    @app.get("/x")
    async def x():
        return "ok"

    async def main():
        return TestClient(app).get("/x").text

    assert asyncio.run(main()) == "ok"


def test_async_exception(app, client) -> None:
    @app.get("/fail")
    async def fail():
        raise ValueError("nope")

    assert client.get("/fail").status_code == 500


# ------------------------------------------------------ optional dependencies
def _run_without_pydantic(code: str) -> subprocess.CompletedProcess[str]:
    prelude = "import sys; sys.modules['pydantic'] = None\n"
    return subprocess.run(
        [sys.executable, "-c", prelude + textwrap.dedent(code)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_core_does_not_import_pydantic() -> None:
    proc = subprocess.run(
        [sys.executable, "-c", "import sys, lambroute; print('pydantic' in sys.modules)"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == "False"


def test_works_without_pydantic() -> None:
    proc = _run_without_pydantic("""
        from lambroute import API
        from lambroute.testing import TestClient
        from lambroute.validation import PYDANTIC_AVAILABLE
        assert not PYDANTIC_AVAILABLE
        app = API(swagger=True)
        @app.get("/x/{n}")
        def x(n: int, flag: bool = False, ids: list[int] | None = None):
            return {"n": n, "flag": flag, "ids": ids}
        c = TestClient(app)
        assert c.get("/x/2", query={"flag": "1", "ids": ["3"]}).json() == {"n": 2, "flag": True, "ids": [3]}
        assert c.get("/x/a").status_code == 422
        assert c.get("/openapi.json").status_code == 200
        print("ok")
    """)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "ok"


def test_model_without_pydantic_fails_clearly() -> None:
    proc = _run_without_pydantic("""
        import uuid
        from lambroute import API, RouteConfigurationError
        app = API()
        class Custom: pass
        try:
            @app.get("/x")
            def x(c: Custom): ...
        except RouteConfigurationError as e:
            assert "lambroute[validation]" in str(e)
            print("ok")
    """)
    assert proc.stdout.strip() == "ok", proc.stderr
