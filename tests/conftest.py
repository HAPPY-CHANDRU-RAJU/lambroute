from __future__ import annotations

from typing import Any

import pytest

from lambroute import API, NATIVE_AVAILABLE
from lambroute.testing import TestClient

ENGINES = ["python", *(["native"] if NATIVE_AVAILABLE else [])]
EVENT_FORMATS = ["http-v2", "http-v1", "rest"]


@pytest.fixture(params=ENGINES)
def engine(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture
def make_app(engine: str):
    def factory(**kwargs: Any) -> API:
        kwargs.setdefault("engine", engine)
        return API(**kwargs)

    return factory


@pytest.fixture
def app(make_app) -> API:
    return make_app(title="Test API")


@pytest.fixture
def client(app: API) -> TestClient:
    return TestClient(app)
