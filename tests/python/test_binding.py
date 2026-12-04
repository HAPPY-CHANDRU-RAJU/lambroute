"""Handler argument binding and scalar coercion."""

from __future__ import annotations

import datetime as dt
import enum
import uuid
from decimal import Decimal
from typing import Annotated, Literal

import pytest
from annotated_types import Ge

from lambroute import Body, Header, Query, Request, RouteConfigurationError


class Color(enum.Enum):
    RED = "red"
    BLUE = "blue"


def test_query_coercion_and_defaults(app, client) -> None:
    @app.get("/search")
    def search(
        q: str,
        limit: int = 10,
        ratio: float = 0.5,
        active: bool = False,
        tags: list[str] | None = None,
        ids: list[int] = [],
        color: Color = Color.RED,
        mode: Literal["a", "b"] = "a",
    ):
        return {
            "q": q,
            "limit": limit,
            "ratio": ratio,
            "active": active,
            "tags": tags,
            "ids": ids,
            "color": color,
            "mode": mode,
        }

    r = client.get(
        "/search",
        query={
            "q": "x",
            "limit": "3",
            "ratio": "1.5",
            "active": "yes",
            "tags": ["a", "b"],
            "ids": ["1", "2"],
            "color": "blue",
            "mode": "b",
        },
    )
    assert r.json() == {
        "q": "x",
        "limit": 3,
        "ratio": 1.5,
        "active": True,
        "tags": ["a", "b"],
        "ids": [1, 2],
        "color": "blue",
        "mode": "b",
    }
    r = client.get("/search", query={"q": "x"})
    assert r.json()["limit"] == 10
    assert r.json()["tags"] is None


def test_missing_and_invalid_collects_all_errors(app, client) -> None:
    @app.get("/search")
    def search(q: str, limit: int = 10, ids: list[int] | None = None, color: Color = Color.RED):
        return {}

    r = client.get("/search", query={"limit": "ten", "ids": ["1", "x"], "color": "green"})
    assert r.status_code == 422
    errors = r.json()["error"]["details"]
    locs = [e["loc"] for e in errors]
    assert ["query", "q"] in locs
    assert ["query", "limit"] in locs
    assert ["query", "ids", 1] in locs
    assert ["query", "color"] in locs


def test_path_param_coercion(app, client) -> None:
    @app.get("/orders/{order_id}/{token}")
    def order(order_id: int, token: uuid.UUID):
        return {"order_id": order_id, "token": token}

    token = uuid.uuid4()
    assert client.get(f"/orders/5/{token}").json() == {"order_id": 5, "token": str(token)}
    r = client.get("/orders/x/not-a-uuid")
    assert r.status_code == 422
    assert {tuple(e["loc"]) for e in r.json()["error"]["details"]} == {
        ("path", "order_id"),
        ("path", "token"),
    }


def test_dates_and_decimals(app, client) -> None:
    @app.get("/report")
    def report(day: dt.date, at: dt.datetime | None = None, amount: Decimal = Decimal("0")):
        return {"day": day, "at": at, "amount": amount}

    r = client.get(
        "/report", query={"day": "2026-01-02", "at": "2026-01-02T03:04:05Z", "amount": "12.50"}
    )
    assert r.json() == {"day": "2026-01-02", "at": "2026-01-02T03:04:05+00:00", "amount": 12.5}


def test_headers_and_markers(app, client) -> None:
    @app.get("/h")
    def h(
        x_tenant_id: str = Header(),
        trace: Annotated[str | None, Header(alias="X-Trace")] = None,
        page: Annotated[int, Query(alias="p")] = 1,
    ):
        return {"tenant": x_tenant_id, "trace": trace, "page": page}

    r = client.get("/h", headers={"X-Tenant-Id": "t1", "X-Trace": "abc"}, query={"p": "2"})
    assert r.json() == {"tenant": "t1", "trace": "abc", "page": 2}
    r = client.get("/h")
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["loc"] == ["header", "x-tenant-id"]


def test_request_injection_and_json(app, client) -> None:
    @app.post("/employees")
    def create(request: Request):
        return {"received": request.json(), "method": request.method}

    r = client.post("/employees", json={"name": "Ana"})
    assert r.json() == {"received": {"name": "Ana"}, "method": "POST"}
    r = client.post("/employees", body="{not json", headers={"content-type": "application/json"})
    assert r.status_code == 400


def test_unannotated_request_param(app, client) -> None:
    @app.get("/r")
    def r(request):
        return {"path": request.path}

    assert client.get("/r").json() == {"path": "/r"}


def test_body_marker_without_model(app, client) -> None:
    @app.post("/raw")
    def raw(payload: dict = Body()):
        return {"keys": sorted(payload)}

    assert client.post("/raw", json={"b": 1, "a": 2}).json() == {"keys": ["a", "b"]}
    assert client.post("/raw").status_code == 422


def test_var_kwargs_receive_path_params(app, client) -> None:
    @app.get("/x/{a}/{b}")
    def x(a: int, **rest):
        return {"a": a, "rest": rest}

    assert client.get("/x/1/two").json() == {"a": 1, "rest": {"b": "two"}}


def test_mutable_defaults_are_not_shared(app, client) -> None:
    @app.get("/m")
    def m(items: list[str] = []):
        items.append("x")
        return items

    assert client.get("/m").json() == ["x"]
    assert client.get("/m").json() == ["x"]


def test_invalid_signatures_rejected(app) -> None:
    with pytest.raises(RouteConfigurationError, match="does not appear"):

        @app.get("/a")
        def a(item_id: int = Query(alias="x")):  # fine
            return item_id

        from lambroute import Path

        @app.get("/b")
        def b(item_id: int = Path()):
            return item_id

    with pytest.raises(RouteConfigurationError, match="positional-only"):

        @app.get("/c")
        def c(x, /):
            return x


def test_annotated_marker_keeps_constraints(app, client) -> None:
    @app.get("/c")
    def c(
        n: Annotated[int, Query(alias="num"), Ge(5)] = 5,
        ids: Annotated[list[int] | None, Query(alias="id")] = None,
    ):
        return {"n": n, "ids": ids}

    assert client.get("/c", query={"num": "7", "id": ["1", "2"]}).json() == {"n": 7, "ids": [1, 2]}
    assert client.get("/c", query={"num": "1"}).status_code == 422
