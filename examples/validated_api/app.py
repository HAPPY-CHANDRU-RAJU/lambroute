"""Pydantic validation. Requires: pip install "lambroute[validation]"."""

from typing import Annotated

from annotated_types import Ge, Le
from pydantic import BaseModel, EmailStr

from lambroute import API, Query

app = API(title="Employees API", version="1.0.0", swagger=True)


class EmployeeCreate(BaseModel):
    name: str
    email: EmailStr
    department: str


class Employee(EmployeeCreate):
    id: int


@app.post("/employees", response_model=Employee, status_code=201, tags=["employees"])
def create_employee(body: EmployeeCreate):
    """Create an employee. Invalid bodies return 422 with field-level errors."""
    return {"id": 1, **body.model_dump()}


@app.get("/employees", response_model=list[Employee], tags=["employees"])
def list_employees(
    department: str | None = None,
    page_size: Annotated[int, Query(description="Items per page"), Ge(1), Le(100)] = 20,
):
    return []


lambda_handler = app  # an API instance is itself a valid Lambda handler
