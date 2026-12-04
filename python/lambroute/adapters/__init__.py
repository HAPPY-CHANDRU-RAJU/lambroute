"""AWS event adapters."""

from .apigateway_http import APIGatewayHttpV2Adapter
from .apigateway_rest import APIGatewayProxyV1Adapter, APIGatewayRestAdapter
from .base import AdapterSelector, EventAdapter

__all__ = [
    "APIGatewayHttpV2Adapter",
    "APIGatewayProxyV1Adapter",
    "APIGatewayRestAdapter",
    "AdapterSelector",
    "EventAdapter",
    "default_adapters",
]


def default_adapters() -> list[EventAdapter]:
    return [APIGatewayHttpV2Adapter(), APIGatewayProxyV1Adapter()]
