from __future__ import annotations

from typing import Annotated

import pytest
from annotated_types import Ge, Le
from pydantic import BaseModel, EmailStr, Field

from lambroute import Request


class Address(BaseModel):
    city: str
    zip: str = Field(pattern=r"^\d{5}$")


class EmployeeCreate(BaseModel):
    name: str
    email: EmailStr
    department: str = "engineering"
    address: Address | None = None


class EmployeeOut(BaseModel):
    id: int
    name: str


def test_body_model_validation(app, client) -> None:
    @app.post("/employees", request_model=EmployeeCreate, status_code=201)
    def create_employee(body: EmployeeCreate):
        return {
            "name": body.name,
            "email": body.email,
            "department": body.department,
            "city": body.address.city if body.address else None,
        }

    r = client.post(
        "/employees",
        json={
            "name": "Ana",
            "email": "ana@example.com",
            "address": {"city": "Lima", "zip": "15001"},
        },
    )
    assert r.status_code == 201
    assert r.json() == {
        "name": "Ana",
        "email": "ana@example.com",
        "department": "engineering",
        "city": "Lima",
    }

    r = client.post(
        "/employees", json={"name": "Ana", "email": "nope", "address": {"city": "Lima", "zip": "1"}}
    )
    assert r.status_code == 422
    locs = [e["loc"] for e in r.json()["error"]["details"]]
    assert ["body", "email"] in locs
    assert ["body", "address", "zip"] in locs
    # Input values are never echoed back.
    assert "nope" not in r.text


def test_missing_and_malformed_body(app, client) -> None:
    @app.post("/employees")
    def create_employee(body: EmployeeCreate):
        return {}

    assert client.post("/employees").json()["error"]["details"][0]["loc"] == ["body"]
    r = client.post("/employees", body="{bad", headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["type"] == "json_invalid"


def test_request_model_without_parameter(app, client) -> None:
    @app.post("/employees", request_model=EmployeeCreate)
    def create_employee(request: Request):
        return {"name": request.state["body"].name}

    assert client.post("/employees", json={"name": "Bo", "email": "b@example.com"}).json() == {
        "name": "Bo"
    }
    assert client.post("/employees", json={"name": "Bo"}).status_code == 422


def test_response_model_filters_and_validates(
    app, client, caplog: pytest.LogCaptureFixture
) -> None:
    @app.get("/employees/{id}", response_model=EmployeeOut)
    def get_employee(id: int):
        return {"id": id, "name": "Ana", "password_hash": "secret"}

    @app.get("/broken", response_model=EmployeeOut)
    def broken():
        return {"id": "not-int"}

    assert client.get("/employees/3").json() == {"id": 3, "name": "Ana"}
    r = client.get("/broken")
    assert r.status_code == 500
    assert "not-int" not in r.text
    assert "response validation failed" in caplog.text


def test_return_model_instance(app, client) -> None:
    @app.get("/e")
    def e():
        return EmployeeOut(id=1, name="x")

    @app.get("/many", response_model=list[EmployeeOut])
    def many():
        return [{"id": 1, "name": "a"}, {"id": 2, "name": "b"}]

    assert client.get("/e").json() == {"id": 1, "name": "x"}
    assert client.get("/many").json() == [{"id": 1, "name": "a"}, {"id": 2, "name": "b"}]


def test_complex_query_type_uses_pydantic(app, client) -> None:
    @app.get("/page")
    def page(size: Annotated[int, Ge(1), Le(100)] = 10):
        return {"size": size}

    assert client.get("/page", query={"size": "50"}).json() == {"size": 50}
    r = client.get("/page", query={"size": "500"})
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["loc"] == ["query", "size"]


def test_unresolvable_annotation_is_reported(app) -> None:
    from lambroute import RouteConfigurationError

    with pytest.raises(RouteConfigurationError, match="could not resolve"):

        @app.get("/bad")
        def bad(x: DoesNotExist):  # type: ignore[name-defined]  # noqa: F821
            return x
