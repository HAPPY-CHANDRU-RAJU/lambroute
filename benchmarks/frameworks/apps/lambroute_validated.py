"""lambroute with Pydantic validation and Swagger UI."""

from pydantic import BaseModel

from lambroute import API

app = API(title="Bench", version="1.0.0", swagger=True)


class ItemIn(BaseModel):
    name: str
    price: float
    tags: list[str] = []


class Item(ItemIn):
    id: int


@app.get("/items/{item_id}", response_model=Item)
def get_item(item_id: int, limit: int = 10):
    return {"id": item_id, "name": "widget", "price": 9.5, "tags": [str(limit)]}


@app.post("/items", response_model=Item, status_code=201)
def create_item(body: ItemIn):
    return {"id": 1, **body.model_dump()}


def handler(event, context):
    return app.resolve(event, context)
