"""Powertools for AWS Lambda with data validation (Pydantic) and Swagger UI."""

from aws_lambda_powertools.event_handler import APIGatewayHttpResolver
from pydantic import BaseModel

app = APIGatewayHttpResolver(enable_validation=True)
app.enable_swagger(path="/swagger")


class ItemIn(BaseModel):
    name: str
    price: float
    tags: list[str] = []


class Item(ItemIn):
    id: int


@app.get("/items/<item_id>")
def get_item(item_id: int, limit: int = 10) -> Item:
    return Item(id=item_id, name="widget", price=9.5, tags=[str(limit)])


@app.post("/items")
def create_item(body: ItemIn) -> tuple[Item, int]:
    return Item(id=1, **body.model_dump()), 201


def handler(event, context):
    return app.resolve(event, context)
