#!/usr/bin/env python3
"""Smoke-test an *installed* lambroute (never the source tree).

Used on every built wheel, inside Alpine containers for the musllinux wheels, on
the sdist built from source, and finally on the package downloaded from PyPI.

Checks that the expected version is installed, the Rust engine loaded (no silent
fallback to pure Python), and a request round-trips through the native router.
Usage: ``EXPECTED_VERSION=0.1.4 python smoke_test.py`` (run from outside the repo).
"""

from __future__ import annotations

import os
import sys


def main() -> int:
    expected = os.environ.get("EXPECTED_VERSION", "")
    os.environ["LAMBROUTE_ENGINE"] = "native"  # fail instead of falling back

    import lambroute
    from lambroute.testing import TestClient

    location = os.path.dirname(lambroute.__file__)
    assert "site-packages" in location, f"imported from the source tree: {location}"
    assert not expected or lambroute.__version__ == expected, (
        f"installed {lambroute.__version__}, expected {expected}"
    )
    assert lambroute.NATIVE_AVAILABLE, "native extension did not load"

    app = lambroute.API(title="smoke", swagger=True)

    @app.get("/items/{item_id}")
    def get_item(item_id: int, q: str = "x") -> dict[str, object]:
        return {"item_id": item_id, "q": q}

    client = TestClient(app)
    response = client.get("/items/7", query={"q": "ok"})
    assert response.status_code == 200, response.text
    assert response.json() == {"item_id": 7, "q": "ok"}, response.json()
    assert client.get("/items/x").status_code == 422
    assert client.get("/nope").status_code == 404
    assert app.engine_name == "native", app.engine_name
    assert client.get("/openapi.json").json()["paths"]

    print(
        f"smoke ok: lambroute {lambroute.__version__} native engine on "
        f"Python {sys.version.split()[0]} ({sys.platform})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
