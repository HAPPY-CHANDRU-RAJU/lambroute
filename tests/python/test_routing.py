from __future__ import annotations

import pytest

from lambroute import RouteConfigurationError, Router
from lambroute.testing import TestClient


def test_prd_customer_crud(app, client) -> None:
    @app.get("/customers")
    def get_customers():
        return {"success": True, "data": []}

    @app.post("/customers")
    def create_customer():
        return {"message": "Customer created"}

    @app.get("/customers/{customer_id}")
    def get_customer(customer_id: str):
        return {"customer_id": customer_id}

    @app.put("/customers/{customer_id}")
    def update_customer(customer_id: str):
        return {"message": "Customer updated"}

    @app.patch("/customers/{customer_id}")
    def patch_customer(customer_id: str):
        return {"message": "Customer patched"}

    @app.delete("/customers/{customer_id}")
    def delete_customer(customer_id: str):
        return {"message": "Customer deleted"}

    assert client.get("/customers").json() == {"success": True, "data": []}
    assert client.post("/customers").json() == {"message": "Customer created"}
    assert client.get("/customers/c-1").json() == {"customer_id": "c-1"}
    assert client.put("/customers/c-1").json() == {"message": "Customer updated"}
    assert client.patch("/customers/c-1").json() == {"message": "Customer patched"}
    assert client.delete("/customers/c-1").json() == {"message": "Customer deleted"}


def test_404_and_405(app, client) -> None:
    @app.get("/items")
    def items():
        return []

    @app.post("/items")
    def create():
        return {}

    r = client.get("/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"

    r = client.delete("/items")
    assert r.status_code == 405
    assert r.header("Allow") == "GET, POST"
    assert r.json()["error"]["code"] == "method_not_allowed"


def test_duplicate_detected_at_decoration(app) -> None:
    @app.get("/a")
    def a():
        return 1

    with pytest.raises(RouteConfigurationError):

        @app.get("/a/")
        def a2():
            return 2


def test_multi_method_route(app, client) -> None:
    @app.route("/both", ["GET", "POST"])
    def both(request):
        return {"method": request.method}

    assert client.get("/both").json() == {"method": "GET"}
    assert client.post("/both").json() == {"method": "POST"}


def test_unsupported_method_rejected(app) -> None:
    with pytest.raises(RouteConfigurationError):
        app.route("/x", "TRACE")(lambda: None)


def test_router_prefix_tags_and_nesting(app, client) -> None:
    customers = Router(prefix="/customers", tags=["customers"])

    @customers.get("/")
    def list_customers():
        return []

    @customers.get("/{customer_id}")
    def get_customer(customer_id: str):
        return {"id": customer_id}

    orders = Router(prefix="/orders", tags=["orders"])

    @orders.get("/{order_id}")
    def get_order(order_id: int):
        return {"order": order_id}

    customers.include_router(orders)
    app.include_router(customers, prefix="/v1")

    assert client.get("/v1/customers").json() == []
    assert client.get("/v1/customers/").json() == []
    assert client.get("/v1/customers/7").json() == {"id": "7"}
    assert client.get("/v1/customers/orders/5").json() == {"order": 5}
    tags = {r.path: r.tags for r in app.routes}
    assert tags["/v1/customers/orders/{order_id}"] == ("customers", "orders")


def test_router_duplicate_detected_on_include(app) -> None:
    r = Router(prefix="/x")

    @r.get("/")
    def one():
        return 1

    @app.get("/x")
    def two():
        return 2

    with pytest.raises(RouteConfigurationError):
        app.include_router(r)


def test_strict_slashes(make_app) -> None:
    app = make_app(strict_slashes=True)

    @app.get("/a")
    def a():
        return "no-slash"

    client = TestClient(app)
    assert client.get("/a").text == "no-slash"
    assert client.get("/a/").status_code == 404


def test_greedy_path(app, client) -> None:
    @app.get("/files/{key+}")
    def get_file(key: str):
        return {"key": key}

    assert client.get("/files/a/b/c.txt").json() == {"key": "a/b/c.txt"}


def test_head_falls_back_to_get_without_body(app, client) -> None:
    @app.get("/ping")
    def ping():
        return {"pong": True}

    r = client.head("/ping")
    assert r.status_code == 200
    assert r.body == b""


def test_percent_encoded_path_params_are_decoded(app) -> None:
    @app.get("/tags/{tag}")
    def tag(tag: str):
        return {"tag": tag}

    for fmt in ("http-v2", "rest"):
        assert TestClient(app, event_format=fmt).get("/tags/a b").json() == {"tag": "a b"}


def test_strip_prefixes_and_stage(make_app) -> None:
    app = make_app(strip_prefixes=["/api"])

    @app.get("/health")
    def health(request):
        return {"prefix": request.path_prefix, "path": request.path}

    v2 = TestClient(app, stage="prod")
    assert v2.get("/api/health").json() == {"prefix": "/prod/api", "path": "/health"}
    rest = TestClient(app, event_format="rest")
    assert rest.get("/api/health").json() == {"prefix": "/api", "path": "/health"}


def test_app_is_callable(app) -> None:
    from lambroute.testing import build_http_v2_event

    @app.get("/")
    def root():
        return "ok"

    assert app(build_http_v2_event("GET", "/"), None)["body"] == "ok"


def test_version_matches_cargo() -> None:
    import pathlib
    import re

    import lambroute

    cargo = pathlib.Path(__file__).parents[2] / "rust" / "Cargo.toml"
    if not cargo.exists():
        pytest.skip("source tree not available")
    match = re.search(r'^version = "([^"]+)"', cargo.read_text(), re.M)
    assert match is not None
    assert lambroute.__version__ == match.group(1)


def test_sync_only_app_does_not_import_asyncio() -> None:
    import subprocess
    import sys

    code = (
        "import sys; from lambroute import API; from lambroute.testing import "
        "build_http_v2_event as e; app = API();\n"
        "@app.get('/')\ndef r(): return 1\n"
        "app.resolve(e('GET', '/'), None); print('asyncio' in sys.modules)"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
