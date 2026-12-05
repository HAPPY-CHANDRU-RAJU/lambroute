"""FastAPI + Mangum with Pydantic models and Swagger UI (/docs)."""

from fastapi import FastAPI
from mangum import Mangum
from pydantic import BaseModel

app = FastAPI(title="Bench", version="1.0.0")


class ItemIn(BaseModel):
    name: str
    price: float
    tags: list[str] = []


class Item(ItemIn):
    id: int


@app.get("/items/{item_id}", response_model=Item)
async def get_item(item_id: int, limit: int = 10):
    return {"id": item_id, "name": "widget", "price": 9.5, "tags": [str(limit)]}


@app.post("/items", response_model=Item, status_code=201)
async def create_item(body: ItemIn):
    return {"id": 1, **body.model_dump()}


handler = Mangum(app, lifespan="off")
