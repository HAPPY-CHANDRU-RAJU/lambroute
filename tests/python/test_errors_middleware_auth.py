from __future__ import annotations

import json
import logging

import pytest

from lambroute import (
    APIKeyAuth,
    BearerAuth,
    CORSConfig,
    ForbiddenError,
    HTTPException,
    JSONResponse,
    NotFoundError,
    RequestLoggingMiddleware,
    Router,
    SecurityHeadersMiddleware,
    UnauthorizedError,
    UnsupportedEventError,
)
from lambroute.testing import TestClient


class OutOfStock(Exception):
    pass


# ---------------------------------------------------------------- exceptions
def test_http_exceptions(app, client) -> None:
    @app.get("/missing")
    def missing():
        raise NotFoundError("Customer not found", details={"id": "1"})

    @app.get("/teapot")
    def teapot():
        raise HTTPException(418, error_code="teapot")

    r = client.get("/missing")
    assert r.status_code == 404
    assert r.json()["error"]["message"] == "Customer not found"
    assert r.json()["error"]["details"] == {"id": "1"}
    assert client.get("/teapot").json()["error"]["code"] == "teapot"


def test_unhandled_exception_hides_details(app, client, caplog: pytest.LogCaptureFixture) -> None:
    @app.get("/boom")
    def boom():
        raise RuntimeError("db password=hunter2")

    r = client.get("/boom")
    assert r.status_code == 500
    assert "hunter2" not in r.text
    assert "Traceback" not in r.text
    assert r.json()["error"]["code"] == "internal_error"
    assert "RuntimeError" in caplog.text  # logged server-side


def test_debug_mode_shows_type_not_traceback(make_app) -> None:
    app = make_app(debug=True)

    @app.get("/boom")
    def boom():
        raise RuntimeError("visible")

    body = TestClient(app).get("/boom").json()
    assert body["error"]["details"] == {"exception": "RuntimeError", "message": "visible"}


def test_debug_from_env(make_app, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAMBROUTE_DEBUG", "true")
    assert make_app().debug is True


def test_custom_exception_handlers(app, client) -> None:
    @app.exception_handler(OutOfStock)
    def out_of_stock(request, exc):
        return JSONResponse({"error": "out_of_stock", "item": str(exc)}, 409)

    @app.exception_handler(NotFoundError)
    def nf(request, exc):
        return {"custom": True}

    @app.get("/buy")
    def buy():
        raise OutOfStock("widget")

    assert client.get("/buy").status_code == 409
    assert client.get("/buy").json() == {"error": "out_of_stock", "item": "widget"}
    r = client.get("/unknown")  # 404 raised by the framework is also customizable
    assert (r.status_code, r.json()) == (404, {"custom": True})


def test_failing_exception_handler_falls_back(app, client) -> None:
    @app.exception_handler(OutOfStock)
    def bad(request, exc):
        raise ValueError("handler bug")

    @app.get("/x")
    def x():
        raise OutOfStock()

    assert client.get("/x").status_code == 500


def test_error_formatter(make_app) -> None:
    app = make_app(error_formatter=lambda status, code, msg, details, req: {"msg": msg})
    assert TestClient(app).get("/x").json() == {"msg": "Not Found"}


def test_unsupported_event(app) -> None:
    with pytest.raises(UnsupportedEventError):
        app.resolve({"Records": []}, None)


def test_invalid_base64_body_is_400(app) -> None:
    from lambroute.testing import build_http_v2_event

    @app.post("/x")
    def x():
        return 1

    event = build_http_v2_event("POST", "/x", body="!!!")
    event["isBase64Encoded"] = True
    assert app.resolve(event, None)["statusCode"] == 400


# ---------------------------------------------------------------- middleware
def test_middleware_order_and_error_visibility(app, client) -> None:
    calls: list[str] = []

    def outer(request, call_next):
        calls.append("outer-in")
        response = call_next(request)
        calls.append(f"outer-out:{response.status_code}")
        response.set_header("X-Outer", "1")
        return response

    @app.middleware
    def first(request, call_next):
        return outer(request, call_next)

    def inner(request, call_next):
        calls.append(f"inner-in:{request.route.path if request.route else None}")
        return call_next(request)

    app.add_middleware(inner)

    @app.get("/fail/{x}")
    def fail(x: str):
        raise ForbiddenError()

    r = client.get("/fail/1")
    assert r.status_code == 403
    assert r.header("x-outer") == "1"
    assert calls == ["outer-in", "inner-in:/fail/{x}", "outer-out:403"]

    calls.clear()
    assert client.get("/nowhere").status_code == 404
    assert calls == ["outer-in", "inner-in:None", "outer-out:404"]


def test_middleware_short_circuit_and_raise(app, client) -> None:
    @app.middleware
    def gate(request, call_next):
        if request.headers.get("x-block"):
            return {"blocked": True}
        if request.headers.get("x-raise"):
            raise UnauthorizedError()
        return call_next(request)

    @app.get("/")
    def root():
        return "ok"

    assert client.get("/", headers={"x-block": "1"}).json() == {"blocked": True}
    assert client.get("/", headers={"x-raise": "1"}).status_code == 401
    assert client.get("/").text == "ok"


def test_logging_middleware_never_logs_bodies(
    app, client, caplog: pytest.LogCaptureFixture
) -> None:
    app.add_middleware(RequestLoggingMiddleware())

    @app.post("/login")
    def login():
        return {"ok": True}

    with caplog.at_level(logging.INFO, logger="lambroute.access"):
        r = client.post("/login", json={"password": "s3cret"}, query={"token": "zq-token"})
    record = json.loads(caplog.records[-1].getMessage())
    assert record["status"] == 200
    assert record["route"] == "/login"
    assert "s3cret" not in caplog.text
    assert "zq-token" not in caplog.text
    assert r.header("x-request-id")


def test_security_headers(app, client) -> None:
    app.add_middleware(SecurityHeadersMiddleware())

    @app.get("/")
    def root():
        return JSONResponse({}, headers={"Cache-Control": "max-age=60"})

    r = client.get("/")
    assert r.header("x-content-type-options") == "nosniff"
    assert r.header("cache-control") == "max-age=60"


# ---------------------------------------------------------------------- auth
def test_api_key_auth(make_app) -> None:
    app = make_app(auth=APIKeyAuth(keys=["k1", "k2"]))

    @app.get("/private")
    def private(request):
        return {"principal": request.principal}

    @app.get("/health", public=True)
    def health():
        return "ok"

    client = TestClient(app)
    assert client.get("/private").status_code == 401
    assert client.get("/private", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/private", headers={"x-api-key": "k2"}).json() == {
        "principal": {"type": "api_key"}
    }
    assert client.get("/health").text == "ok"


def test_bearer_auth_and_authorization(make_app) -> None:
    def verify(token, request):
        if token == "boom":
            raise RuntimeError("decoder crashed")
        return {"sub": "u1", "scopes": ["read"]} if token == "good" else None

    app = make_app(auth=BearerAuth(verify))

    @app.get("/me")
    def me(request):
        return request.principal

    @app.delete("/admin", authorize=lambda req: "admin" in req.principal["scopes"])
    def admin():
        return "deleted"

    client = TestClient(app)
    r = client.get("/me")
    assert r.status_code == 401
    assert r.header("www-authenticate") == "Bearer"
    assert client.get("/me", headers={"Authorization": "Basic x"}).status_code == 401
    assert client.get("/me", headers={"Authorization": "Bearer bad"}).status_code == 401
    r = client.get("/me", headers={"Authorization": "Bearer boom"})
    assert r.status_code == 401
    assert "crashed" not in r.text
    assert client.get("/me", headers={"Authorization": "Bearer good"}).json()["sub"] == "u1"
    assert client.delete("/admin", headers={"Authorization": "Bearer good"}).status_code == 403


def test_router_level_auth(app) -> None:
    admin = Router(prefix="/admin", auth=APIKeyAuth(validator=lambda k, r: k == "root" or None))

    @admin.get("/stats")
    def stats():
        return {}

    app.include_router(admin)
    client = TestClient(app)
    assert client.get("/admin/stats").status_code == 401
    assert client.get("/admin/stats", headers={"x-api-key": "root"}).status_code == 200


def test_api_key_requires_exactly_one_source() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        APIKeyAuth()
    with pytest.raises(ValueError, match="empty"):
        APIKeyAuth(keys=[])


# ---------------------------------------------------------------------- cors
def test_cors_preflight_and_headers(make_app) -> None:
    app = make_app(
        cors=CORSConfig(
            allow_origins=["https://app.example.com"],
            allow_credentials=True,
            expose_headers=["X-Total"],
        ),
        auth=APIKeyAuth(keys=["k"]),
    )

    @app.get("/data")
    def data():
        return []

    client = TestClient(app)
    pre = client.options(
        "/data",
        headers={"Origin": "https://app.example.com", "Access-Control-Request-Method": "GET"},
    )
    assert pre.status_code == 204  # preflight bypasses auth
    assert pre.header("access-control-allow-origin") == "https://app.example.com"
    assert pre.header("access-control-allow-credentials") == "true"

    bad = client.options(
        "/data", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert bad.status_code == 403

    r = client.get("/data", headers={"Origin": "https://app.example.com", "x-api-key": "k"})
    assert r.header("access-control-allow-origin") == "https://app.example.com"
    assert r.header("vary") == "Origin"
    assert r.header("access-control-expose-headers") == "X-Total"
    # Errors also carry CORS headers so browsers can read them.
    r = client.get("/data", headers={"Origin": "https://app.example.com"})
    assert r.status_code == 401
    assert r.header("access-control-allow-origin") == "https://app.example.com"
    # Disallowed origin gets no CORS headers.
    r = client.get("/data", headers={"Origin": "https://evil.example", "x-api-key": "k"})
    assert r.header("access-control-allow-origin") is None


def test_cors_wildcard_rejects_credentials() -> None:
    with pytest.raises(ValueError, match="allow_credentials"):
        CORSConfig(allow_credentials=True)


def test_cors_true_is_permissive(make_app) -> None:
    app = make_app(cors=True)

    @app.get("/x")
    def x():
        return 1

    r = TestClient(app).get("/x", headers={"Origin": "https://a.b"})
    assert r.header("access-control-allow-origin") == "*"
