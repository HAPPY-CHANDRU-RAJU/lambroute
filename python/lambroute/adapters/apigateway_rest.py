"""API Gateway REST API proxy events and HTTP API payload format 1.0.

Both use the same "version 1" proxy shape (``httpMethod``, ``path``,
``multiValueHeaders`` ...).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..datastructures import Headers, QueryParams
from ..request import Request
from ..response import Response
from .base import EventAdapter, decode_body, encode_body, parse_cookie_header, strip_prefix

__all__ = ["APIGatewayProxyV1Adapter", "APIGatewayRestAdapter"]


def _multi(
    single: Mapping[str, Any] | None, multi: Mapping[str, Any] | None
) -> list[tuple[str, str]]:
    if multi:
        return [(k, str(v)) for k, values in multi.items() for v in (values or ())]
    if single:
        return [(k, str(v)) for k, v in single.items() if v is not None]
    return []


class APIGatewayProxyV1Adapter(EventAdapter):
    name = "apigateway-v1"
    path_is_encoded = False

    def can_handle(self, event: Mapping[str, Any]) -> bool:
        return "httpMethod" in event and "requestContext" in event and event.get("version") != "2.0"

    def to_request(
        self, event: Mapping[str, Any], context: Any, strip_prefixes: Sequence[str] = ()
    ) -> Request:
        ctx: Mapping[str, Any] = event.get("requestContext") or {}
        headers = Headers(_multi(event.get("headers"), event.get("multiValueHeaders")))
        query = QueryParams(
            _multi(event.get("queryStringParameters"), event.get("multiValueQueryStringParameters"))
        )
        path, removed = strip_prefix(event.get("path") or "/", strip_prefixes)
        identity = ctx.get("identity") or {}
        return Request(
            method=event.get("httpMethod") or "GET",
            path=path,
            headers=headers,
            query=query,
            body=decode_body(event.get("body"), bool(event.get("isBase64Encoded"))),
            cookies=parse_cookie_header(headers.get_all("cookie")),
            request_id=ctx.get("requestId") or getattr(context, "aws_request_id", None),
            source_ip=identity.get("sourceIp"),
            stage=ctx.get("stage"),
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
            result["multiValueHeaders"] = {"Set-Cookie": list(response.cookies)}
        return result


#: Alias: REST API and HTTP API v1.0 share the same payload format.
APIGatewayRestAdapter = APIGatewayProxyV1Adapter
