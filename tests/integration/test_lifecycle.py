"""End-to-end lifecycle across REST API, HTTP API v1.0 and HTTP API v2.0 events."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import BaseModel

from lambroute import (
    API,
    APIKeyAuth,
    CORSConfig,
    NotFoundError,
    Request,
    RequestLoggingMiddleware,
    Response,
    Router,
)
from lambroute.testing import FakeLambdaContext, TestClient, build_rest_event

FORMATS = ["http-v2", "http-v1", "rest"]


class CustomerIn(BaseModel):
    name: str
    email: str


DB: dict[str, dict] = {}


def build_app(engine: str) -> API:
    DB.clear()
    app = API(
        title="Customer Management API",
        version="1.0.0",
        swagger=True,
        engine=engine,
        auth=APIKeyAuth(keys=["secret"]),
        cors=CORSConfig(allow_origins=["https://ui.test"]),
    )
    app.add_middleware(RequestLoggingMiddleware())

    @app.middleware
    def tenant(request: Request, call_next):
        request.state["tenant"] = request.headers.get("x-tenant", "default")
        response = call_next(request)
        response.set_header("X-Tenant", request.state["tenant"])
        return response

    customers = Router(prefix="/customers", tags=["customers"])

    @customers.get("/")
    def list_customers(limit: int = 10, request: Request = None):  # type: ignore[assignment]
        return {"items": list(DB.values())[:limit], "tenant": request.state["tenant"]}

    @customers.post("/", status_code=201)
    def create_customer(body: CustomerIn):
        cid = str(len(DB) + 1)
        DB[cid] = {"id": cid, **body.model_dump()}
        return DB[cid]

    @customers.get("/{customer_id}")
    async def get_customer(customer_id: str):
        await asyncio.sleep(0)
        if customer_id not in DB:
            raise NotFoundError("Customer not found")
        return DB[customer_id]

    @customers.delete("/{customer_id}")
    def delete_customer(customer_id: str):
        DB.pop(customer_id, None)

    app.include_router(customers)

    @app.get("/health", public=True)
    def health():
        return Response("ok", headers={"Cache-Control": "no-store"})

    return app


@pytest.mark.parametrize("fmt", FORMATS)
def test_full_lifecycle(engine: str, fmt: str) -> None:
    app = build_app(engine)
    client = TestClient(app, event_format=fmt)
    auth = {"X-API-Key": "secret", "X-Tenant": "acme"}

    assert client.get("/health").text == "ok"
    assert client.get("/customers").status_code == 401

    r = client.post("/customers", headers=auth, json={"name": "Ana", "email": "a@x.io"})
    assert r.status_code == 201
    cid = r.json()["id"]

    r = client.get(f"/customers/{cid}", headers=auth)
    assert r.json() == {"id": cid, "name": "Ana", "email": "a@x.io"}
    assert r.header("x-tenant") == "acme"

    r = client.get("/customers", headers=auth, query={"limit": "5"})
    assert r.json()["tenant"] == "acme"
    assert len(r.json()["items"]) == 1

    assert client.post("/customers", headers=auth, json={"name": "x"}).status_code == 422
    assert client.get("/customers/999", headers=auth).status_code == 404
    assert client.put("/customers/1", headers=auth).status_code == 405
    assert client.get("/nope", headers=auth).status_code == 404

    r = client.delete(f"/customers/{cid}", headers=auth)
    assert r.status_code == 204
    assert r.body == b""

    pre = client.options(
        "/customers", headers={"Origin": "https://ui.test", "Access-Control-Request-Method": "POST"}
    )
    assert pre.status_code == 204

    assert client.get("/openapi.json").json()["info"]["title"] == "Customer Management API"


def test_raw_event_shapes(engine: str) -> None:
    """Exact response contract for API Gateway."""
    app = build_app(engine)
    event = build_rest_event("GET", "/health")
    result = app.resolve(event, FakeLambdaContext())
    assert result == {
        "statusCode": 200,
        "headers": {
            "Cache-Control": "no-store",
            "X-Tenant": "default",
            "X-Request-Id": result["headers"]["X-Request-Id"],
        },
        "body": "ok",
        "isBase64Encoded": False,
    }


def test_null_fields_in_v1_events(engine: str) -> None:
    app = build_app(engine)
    event = build_rest_event("GET", "/health")
    event.update(
        headers=None,
        multiValueHeaders=None,
        queryStringParameters=None,
        multiValueQueryStringParameters=None,
        body=None,
    )
    assert app.resolve(event, None)["statusCode"] == 200


def test_http_v2_comma_joined_query_and_cookies(engine: str) -> None:
    from lambroute.testing import build_http_v2_event

    app = API(engine=engine)

    @app.get("/q")
    def q(request: Request, ids: list[int]):
        return {"ids": ids, "session": request.cookies.get("session")}

    event = build_http_v2_event("GET", "/q", query={"ids": ["1", "2"]}, cookies=["session=abc"])
    import json

    assert json.loads(app.resolve(event, None)["body"]) == {"ids": [1, 2], "session": "abc"}
