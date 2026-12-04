"""Basic CRUD API. Deploy with handler `app.lambda_handler`."""

from lambroute import API, NotFoundError, Router

app = API(
    title="Customer Management API",
    version="1.0.0",
    description="Customer management services",
    swagger=True,
)

customers = Router(prefix="/customers", tags=["customers"])
_DB: dict[str, dict] = {}


@customers.get("/")
def list_customers(limit: int = 20):
    """List customers."""
    return {"success": True, "data": list(_DB.values())[:limit]}


@customers.get("/{customer_id}")
def get_customer(customer_id: str):
    """Get one customer."""
    try:
        return _DB[customer_id]
    except KeyError:
        raise NotFoundError("Customer not found") from None


@customers.delete("/{customer_id}")
def delete_customer(customer_id: str):
    _DB.pop(customer_id, None)  # returns None -> 204 No Content


app.include_router(customers)


def lambda_handler(event, context):
    return app.resolve(event, context)
