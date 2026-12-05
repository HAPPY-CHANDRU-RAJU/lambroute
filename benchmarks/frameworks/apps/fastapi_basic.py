"""FastAPI + Mangum. FastAPI always validates with Pydantic and serves /docs.

`async def` endpoints: FastAPI runs plain `def` endpoints in a thread pool,
which is ~5x slower per request under Mangum, so this is its fastest setup.
"""

from fastapi import FastAPI
from mangum import Mangum

app = FastAPI(title="Bench", version="1.0.0")


@app.get("/items/{item_id}")
async def get_item(item_id: int, limit: int = 10):
    return {"id": item_id, "limit": limit, "name": "widget"}


handler = Mangum(app, lifespan="off")
