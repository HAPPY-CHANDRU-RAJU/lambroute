"""API Gateway HTTP API payload format 2.0 (also used by Lambda Function URLs)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import parse_qsl

from ..datastructures import Headers, QueryParams
from ..request import Request
from ..response import Response
from .base import EventAdapter, decode_body, encode_body, parse_cookie_header, strip_prefix

__all__ = ["APIGatewayHttpV2Adapter"]


class APIGatewayHttpV2Adapter(EventAdapter):
    """HTTP API v2 adapter.

    Args:
        strip_stage: Remove ``/{stage}`` from ``rawPath`` for named stages
            (HTTP API includes it when invoked via the default endpoint).
    """

    name = "apigateway-v2"
    path_is_encoded = True

    def __init__(self, *, strip_stage: bool = True) -> None:
        self.strip_stage = strip_stage

    def can_handle(self, event: Mapping[str, Any]) -> bool:
        return event.get("version") == "2.0" and "http" in (event.get("requestContext") or {})

    def to_request(
        self, event: Mapping[str, Any], context: Any, strip_prefixes: Sequence[str] = ()
    ) -> Request:
        ctx: Mapping[str, Any] = event.get("requestContext") or {}
        http: Mapping[str, Any] = ctx.get("http") or {}
        headers = Headers((k, str(v)) for k, v in (event.get("headers") or {}).items())

        raw_query = event.get("rawQueryString")
        if raw_query:
            query = QueryParams(parse_qsl(raw_query, keep_blank_values=True))
        else:
            qsp = event.get("queryStringParameters") or {}
            query = QueryParams((k, str(v)) for k, v in qsp.items())

        cookies = parse_cookie_header(event.get("cookies") or headers.get_all("cookie"))

        path = event.get("rawPath") or http.get("path") or "/"
        stage = ctx.get("stage")
        removed = ""
        if self.strip_stage and stage and stage != "$default":
            path, removed = strip_prefix(path, (f"/{stage}",))
        path, more = strip_prefix(path, strip_prefixes)
        removed += more

        return Request(
            method=http.get("method") or "GET",
            path=path,
            headers=headers,
            query=query,
            body=decode_body(event.get("body"), bool(event.get("isBase64Encoded"))),
            cookies=cookies,
            request_id=ctx.get("requestId") or getattr(context, "aws_request_id", None),
            source_ip=http.get("sourceIp"),
            stage=stage,
            path_prefix=removed,
            event=event,
            lambda_context=context,
            request_context=ctx,
        )

    def to_lambda_response(self, response: Response, request: Request) -> dict[str, Any]:
        body, is_b64 = encode_body(response)
        result: dict[str, Any] = {
            "statusCode": response.status_code,
            "headers": dict(response.headers),
            "body": body,
            "isBase64Encoded": is_b64,
        }
        if response.cookies:
            result["cookies"] = list(response.cookies)
        return result
