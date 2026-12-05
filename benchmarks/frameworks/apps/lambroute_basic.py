"""lambroute, no Pydantic: typed path/query parameters, no Swagger."""

from lambroute import API

app = API(title="Bench", version="1.0.0")


@app.get("/items/{item_id}")
def get_item(item_id: int, limit: int = 10):
    return {"id": item_id, "limit": limit, "name": "widget"}


def handler(event, context):
    return app.resolve(event, context)
