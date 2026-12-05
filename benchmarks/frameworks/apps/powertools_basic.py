"""Powertools for AWS Lambda, no validation: path params arrive as str."""

from aws_lambda_powertools.event_handler import APIGatewayHttpResolver

app = APIGatewayHttpResolver()


@app.get("/items/<item_id>")
def get_item(item_id: str):
    limit = int(app.current_event.get_query_string_value("limit", "10"))
    return {"id": int(item_id), "limit": limit, "name": "widget"}


def handler(event, context):
    return app.resolve(event, context)
