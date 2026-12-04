"""Local testing without deploying: simulated API Gateway events and a client.

Example::

    from lambroute.testing import TestClient

    client = TestClient(app)                       # HTTP API v2 events by default
    resp = client.get("/customers/42", query={"expand": "orders"})
    assert resp.status_code == 200
    assert resp.json() == {"customer_id": "42"}

    TestClient(app, event_format="rest")           # REST API proxy events
    TestClient(app, event_format="http-v1")        # HTTP API payload 1.0
"""

from __future__ import annotations

import base64
import json as _json
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlencode

__all__ = [
    "FakeLambdaContext",
    "TestClient",
    "TestResponse",
    "build_http_v1_event",
    "build_http_v2_event",
    "build_rest_event",
]

QueryInput = Mapping[str, str | Sequence[str]] | None


@dataclass
class FakeLambdaContext:
    function_name: str = "lambroute-test"
    function_version: str = "$LATEST"
    memory_limit_in_mb: int = 128
    aws_request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    invoked_function_arn: str = "arn:aws:lambda:us-east-1:123456789012:function:lambroute-test"
    log_group_name: str = "/aws/lambda/lambroute-test"
    log_stream_name: str = "test"

    def get_remaining_time_in_millis(self) -> int:
        return 30_000


def _query_pairs(query: QueryInput) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for key, value in (query or {}).items():
        if isinstance(value, str):
            pairs.append((key, value))
        else:
            pairs.extend((key, str(v)) for v in value)
    return pairs


def _body(body: str | bytes | None, json: Any) -> tuple[str | None, bool, str | None]:
    if json is not None:
        return _json.dumps(json), False, "application/json"
    if isinstance(body, bytes):
        return base64.b64encode(body).decode("ascii"), True, None
    return body, False, None


def _v1_event(
    method: str,
    path: str,
    *,
    headers: Mapping[str, str] | None,
    query: QueryInput,
    body: str | bytes | None,
    json: Any,
    stage: str,
    version: str,
) -> dict[str, Any]:
    raw_body, is_b64, ctype = _body(body, json)
    hdrs = dict(headers or {})
    if ctype and not any(k.lower() == "content-type" for k in hdrs):
        hdrs["Content-Type"] = ctype
    pairs = _query_pairs(query)
    multi_q: dict[str, list[str]] = {}
    for k, v in pairs:
        multi_q.setdefault(k, []).append(v)
    event: dict[str, Any] = {
        "resource": path,
        "path": path,
        "httpMethod": method.upper(),
        "headers": hdrs or None,
        "multiValueHeaders": {k: [v] for k, v in hdrs.items()} or None,
        "queryStringParameters": {k: v[-1] for k, v in multi_q.items()} or None,
        "multiValueQueryStringParameters": multi_q or None,
        "pathParameters": None,
        "stageVariables": None,
        "requestContext": {
            "resourcePath": path,
            "httpMethod": method.upper(),
            "path": f"/{stage}{path}",
            "stage": stage,
            "requestId": str(uuid.uuid4()),
            "identity": {"sourceIp": "127.0.0.1", "userAgent": "lambroute-testclient"},
        },
        "body": raw_body,
        "isBase64Encoded": is_b64,
    }
    if version == "1.0":
        event["version"] = "1.0"
    return event


def build_rest_event(
    method: str,
    path: str,
    *,
    headers: Mapping[str, str] | None = None,
    query: QueryInput = None,
    body: str | bytes | None = None,
    json: Any = None,
    stage: str = "test",
) -> dict[str, Any]:
    """API Gateway REST API proxy integration event."""
    return _v1_event(
        method,
        path,
        headers=headers,
        query=query,
        body=body,
        json=json,
        stage=stage,
        version="rest",
    )


def build_http_v1_event(
    method: str,
    path: str,
    *,
    headers: Mapping[str, str] | None = None,
    query: QueryInput = None,
    body: str | bytes | None = None,
    json: Any = None,
    stage: str = "$default",
) -> dict[str, Any]:
    """API Gateway HTTP API payload format 1.0 event."""
    return _v1_event(
        method, path, headers=headers, query=query, body=body, json=json, stage=stage, version="1.0"
    )


def build_http_v2_event(
    method: str,
    path: str,
    *,
    headers: Mapping[str, str] | None = None,
    query: QueryInput = None,
    body: str | bytes | None = None,
    json: Any = None,
    cookies: Sequence[str] | None = None,
    stage: str = "$default",
) -> dict[str, Any]:
    """API Gateway HTTP API payload format 2.0 event (also Lambda Function URLs)."""
    raw_body, is_b64, ctype = _body(body, json)
    hdrs = {k.lower(): v for k, v in (headers or {}).items()}
    if ctype:
        hdrs.setdefault("content-type", ctype)
    pairs = _query_pairs(query)
    grouped: dict[str, list[str]] = {}
    for k, v in pairs:
        grouped.setdefault(k, []).append(v)
    raw_path = quote(path, safe="/:@!$&'()*+,;=-._~%")
    if stage != "$default":
        raw_path = f"/{stage}{raw_path}"
    event: dict[str, Any] = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": raw_path,
        "rawQueryString": urlencode(pairs),
        "headers": hdrs,
        "queryStringParameters": {k: ",".join(v) for k, v in grouped.items()} or None,
        "requestContext": {
            "accountId": "123456789012",
            "apiId": "api-id",
            "domainName": "id.execute-api.us-east-1.amazonaws.com",
            "http": {
                "method": method.upper(),
                "path": raw_path,
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
                "userAgent": "lambroute-testclient",
            },
            "requestId": str(uuid.uuid4()),
            "routeKey": "$default",
            "stage": stage,
        },
        "body": raw_body,
        "isBase64Encoded": is_b64,
    }
    if cookies:
        event["cookies"] = list(cookies)
    return event


@dataclass
class TestResponse:
    __test__ = False  # not a pytest test class

    status_code: int
    headers: dict[str, str]
    body: bytes
    raw: dict[str, Any]

    @property
    def text(self) -> str:
        return self.body.decode("utf-8")

    def json(self) -> Any:
        return _json.loads(self.body) if self.body else None

    @property
    def cookies(self) -> list[str]:
        if "cookies" in self.raw:
            return list(self.raw["cookies"])
        return list((self.raw.get("multiValueHeaders") or {}).get("Set-Cookie", []))

    def header(self, name: str) -> str | None:
        lowered = name.lower()
        return next((v for k, v in self.headers.items() if k.lower() == lowered), None)


class TestClient:
    """Invokes an app with simulated events and returns :class:`TestResponse`."""

    __test__ = False

    def __init__(
        self, app: Any, *, event_format: str = "http-v2", stage: str | None = None
    ) -> None:
        builders: dict[str, Callable[..., dict[str, Any]]] = {
            "http-v2": build_http_v2_event,
            "http-v1": build_http_v1_event,
            "rest": build_rest_event,
        }
        if event_format not in builders:
            raise ValueError(f"event_format must be one of {sorted(builders)}")
        self.app = app
        self.event_format = event_format
        self._build: Callable[..., dict[str, Any]] = builders[event_format]
        self.stage = stage

    def request(
        self,
        method: str,
        path: str,
        *,
        headers: Mapping[str, str] | None = None,
        query: QueryInput = None,
        body: str | bytes | None = None,
        json: Any = None,
        context: Any = None,
    ) -> TestResponse:
        kwargs: dict[str, Any] = {"headers": headers, "query": query, "body": body, "json": json}
        if self.stage is not None:
            kwargs["stage"] = self.stage
        event = self._build(method, path, **kwargs)
        raw = self.app.resolve(event, context or FakeLambdaContext())
        payload = raw.get("body") or ""
        data = base64.b64decode(payload) if raw.get("isBase64Encoded") else payload.encode("utf-8")
        return TestResponse(raw["statusCode"], dict(raw.get("headers") or {}), data, raw)

    def get(self, path: str, **kwargs: Any) -> TestResponse:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> TestResponse:
        return self.request("POST", path, **kwargs)

    def put(self, path: str, **kwargs: Any) -> TestResponse:
        return self.request("PUT", path, **kwargs)

    def patch(self, path: str, **kwargs: Any) -> TestResponse:
        return self.request("PATCH", path, **kwargs)

    def delete(self, path: str, **kwargs: Any) -> TestResponse:
        return self.request("DELETE", path, **kwargs)

    def options(self, path: str, **kwargs: Any) -> TestResponse:
        return self.request("OPTIONS", path, **kwargs)

    def head(self, path: str, **kwargs: Any) -> TestResponse:
        return self.request("HEAD", path, **kwargs)
