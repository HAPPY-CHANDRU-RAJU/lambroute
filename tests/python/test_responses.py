from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from decimal import Decimal

from lambroute import DefaultSerializer, JSONResponse, Response
from lambroute.testing import TestClient


def test_return_types(app, client) -> None:
    @app.get("/dict")
    def d():
        return {"a": 1}

    @app.get("/list")
    def lst():
        return [1, 2]

    @app.get("/str")
    def s():
        return "hello"

    @app.get("/num")
    def n():
        return 3.5

    @app.get("/bool")
    def b():
        return False

    @app.get("/none")
    def none():
        return None

    @app.post("/none-201", status_code=201)
    def none201():
        return None

    assert client.get("/dict").json() == {"a": 1}
    assert client.get("/dict").header("content-type") == "application/json"
    assert client.get("/list").json() == [1, 2]
    r = client.get("/str")
    assert r.text == "hello"
    assert r.header("content-type").startswith("text/plain")
    assert client.get("/num").json() == 3.5
    assert client.get("/bool").json() is False
    r = client.get("/none")
    assert (r.status_code, r.body) == (204, b"")
    assert client.post("/none-201").status_code == 201


def test_tuples_status_and_headers(app, client) -> None:
    @app.post("/t")
    def t():
        return {"ok": True}, 202, {"X-Custom": "1"}

    r = client.post("/t")
    assert (r.status_code, r.json(), r.header("x-custom")) == (202, {"ok": True}, "1")


def test_custom_response_cookies_and_binary(app) -> None:
    @app.get("/cookie")
    def cookie():
        return Response("ok", 200, {"X-A": "b"}, cookies=["a=1; HttpOnly", "b=2"])

    @app.get("/bin")
    def binary():
        return b"\x89PNG\x00\x01"

    @app.get("/json")
    def j():
        return JSONResponse({"x": 1}, 418)

    for fmt in ("http-v2", "http-v1", "rest"):
        client = TestClient(app, event_format=fmt)
        r = client.get("/cookie")
        assert r.cookies == ["a=1; HttpOnly", "b=2"]
        r = client.get("/bin")
        assert r.raw["isBase64Encoded"] is True
        assert r.body == b"\x89PNG\x00\x01"
        assert client.get("/json").status_code == 418


def test_rich_json_types(app, client) -> None:
    @dataclasses.dataclass
    class Point:
        x: int
        y: int

    u = uuid.uuid4()

    @app.get("/rich")
    def rich():
        return {
            "when": dt.datetime(2026, 1, 1, 12, 0, tzinfo=dt.timezone.utc),
            "id": u,
            "int_dec": Decimal("10"),
            "dec": Decimal("1.25"),
            "pt": Point(1, 2),
            "s": {1},
            "unicode": "café",
        }

    assert client.get("/rich").json() == {
        "when": "2026-01-01T12:00:00+00:00",
        "id": str(u),
        "int_dec": 10,
        "dec": 1.25,
        "pt": {"x": 1, "y": 2},
        "s": [1],
        "unicode": "café",
    }


def test_custom_envelope(make_app) -> None:
    app = make_app(
        serializer=DefaultSerializer(envelope=lambda data, request: {"success": True, "data": data})
    )

    @app.get("/x")
    def x():
        return [1]

    assert TestClient(app).get("/x").json() == {"success": True, "data": [1]}


def test_base64_request_body(app) -> None:
    @app.post("/upload")
    def upload(request):
        return {"size": len(request.body)}

    for fmt in ("http-v2", "rest"):
        assert TestClient(app, event_format=fmt).post("/upload", body=b"\x00\x01\x02").json() == {
            "size": 3
        }
