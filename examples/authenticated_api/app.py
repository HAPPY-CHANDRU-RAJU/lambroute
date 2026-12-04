"""JWT (bearer) authentication with PyJWT, API keys for machine clients.

lambroute does not depend on PyJWT; any verifier callable works.
"""

import os

import jwt  # pip install pyjwt[crypto]

from lambroute import API, APIKeyAuth, BearerAuth, Router

PUBLIC_KEY = os.environ.get("JWT_PUBLIC_KEY", "")


def verify_jwt(token: str, request):
    # Raises on invalid/expired tokens -> 401 without leaking details.
    return jwt.decode(token, PUBLIC_KEY, algorithms=["RS256"], audience="orders-api")


app = API(
    title="Orders API",
    swagger=True,
    auth=BearerAuth(verify_jwt),  # default for every route
    docs_auth=APIKeyAuth(keys=[os.environ.get("DOCS_KEY", "change-me")]),
)


def has_scope(scope: str):
    return lambda request: scope in request.principal.get("scope", "").split()


@app.get("/health", public=True)
def health():
    return "ok"


@app.get("/orders/{order_id}", authorize=has_scope("orders:read"))
def get_order(order_id: int, request):
    return {"id": order_id, "owner": request.principal["sub"]}


internal = Router(prefix="/internal", auth=APIKeyAuth(keys=[os.environ.get("INTERNAL_KEY", "x")]))


@internal.post("/reindex")
def reindex():
    return {"status": "queued"}


app.include_router(internal)
lambda_handler = app
