"""Routing-engine contract tests, run against both engines, plus a parity fuzz test."""

from __future__ import annotations

import random

import pytest

from lambroute import NATIVE_AVAILABLE, RouteConfigurationError
from lambroute.routing.engine import create_engine


@pytest.fixture
def eng(engine: str):
    return create_engine(engine=engine)


def test_engine_name(engine: str, eng) -> None:
    assert eng.name == engine


def test_static_and_dynamic(eng) -> None:
    eng.add("GET", "/", 0)
    eng.add("GET", "/customers", 1)
    eng.add("GET", "/customers/{customer_id}", 2)
    eng.add("GET", "/customers/{customer_id}/orders/{order_id}", 3)
    assert eng.match_route("GET", "/") == (0, {})
    assert eng.match_route("GET", "/customers/") == (1, {})
    assert eng.match_route("GET", "/customers/7") == (2, {"customer_id": "7"})
    assert eng.match_route("GET", "/customers/7/orders/9") == (
        3,
        {"customer_id": "7", "order_id": "9"},
    )
    assert len(eng) == 4


def test_priority_and_backtracking(eng) -> None:
    eng.add("GET", "/users/me", 0)
    eng.add("GET", "/users/{id}", 1)
    eng.add("GET", "/a/b/c", 2)
    eng.add("GET", "/a/{x}/d", 3)
    assert eng.match_route("GET", "/users/me") == (0, {})
    assert eng.match_route("GET", "/users/x") == (1, {"id": "x"})
    assert eng.match_route("GET", "/a/b/d") == (3, {"x": "b"})


def test_greedy(eng) -> None:
    eng.add("GET", "/files/{key+}", 0)
    assert eng.match_route("GET", "/files/a/b/c.txt") == (0, {"key": "a/b/c.txt"})
    assert eng.match_route("GET", "/files") == (None, ())


def test_405_and_404(eng) -> None:
    eng.add("POST", "/items", 0)
    eng.add("GET", "/items", 1)
    assert eng.match_route("DELETE", "/items") == (None, ("GET", "POST"))
    assert eng.match_route("GET", "/missing") == (None, ())


def test_head_uses_get(eng) -> None:
    eng.add("GET", "/ping", 0)
    assert eng.match_route("HEAD", "/ping") == (0, {})


@pytest.mark.parametrize(
    ("path", "code"),
    [
        ("", "invalid_path"),
        ("/users/{", "invalid_path"),
        ("/users/{}", "invalid_path"),
        ("/users/x{id}", "invalid_path"),
        ("/users/{id}/{id}", "invalid_path"),
        ("/files/{p+}/x", "invalid_path"),
        ("/a b", "invalid_path"),
        ("/q?x", "invalid_path"),
        ("/users/{bad-name}", "invalid_path"),
    ],
)
def test_invalid_paths(eng, path: str, code: str) -> None:
    with pytest.raises(RouteConfigurationError) as info:
        eng.add("GET", path, 0)
    assert info.value.code == code


def test_duplicates_and_conflicts(eng) -> None:
    eng.add("GET", "/users/{id}", 0)
    with pytest.raises(RouteConfigurationError) as dup:
        eng.add("GET", "/users/{id}/", 1)
    assert dup.value.code == "duplicate_route"
    with pytest.raises(RouteConfigurationError) as conflict:
        eng.add("GET", "/users/{user_id}/posts", 2)
    assert conflict.value.code == "conflicting_parameter"
    with pytest.raises(RouteConfigurationError) as bad_method:
        eng.add("get", "/x", 3)
    assert bad_method.value.code == "invalid_method"
    assert len(eng) == 1


def test_strict_slashes(engine: str) -> None:
    eng = create_engine(strict_slashes=True, engine=engine)
    eng.add("GET", "/a", 0)
    eng.add("GET", "/a/", 1)
    assert eng.match_route("GET", "/a") == (0, {})
    assert eng.match_route("GET", "/a/") == (1, {})
    assert eng.normalize("//a//") == "/a/"


def test_normalize(eng) -> None:
    assert eng.normalize("") == "/"
    assert eng.normalize("//x///y//") == "/x/y"


def test_native_required_without_extension(monkeypatch: pytest.MonkeyPatch) -> None:
    from lambroute.routing import engine as engine_mod

    monkeypatch.setattr(engine_mod, "NATIVE_AVAILABLE", False)
    monkeypatch.setattr(engine_mod, "_NATIVE_IMPORT_ERROR", ImportError("simulated"))
    with pytest.raises(ImportError, match="LAMBROUTE_ENGINE=python"):
        create_engine(engine="native")


def test_env_selects_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAMBROUTE_ENGINE", "python")
    assert create_engine().name == "python"
    monkeypatch.setenv("LAMBROUTE_ENGINE", "bogus")
    with pytest.raises(ValueError, match="LAMBROUTE_ENGINE"):
        create_engine()


@pytest.mark.skipif(not NATIVE_AVAILABLE, reason="native extension not built")
@pytest.mark.parametrize("strict", [False, True])
def test_native_python_parity_fuzz(strict: bool) -> None:
    """Random route tables and requests must produce identical results."""
    rng = random.Random(1234 + strict)
    words = ["a", "b", "users", "me", "x", "files", ""]
    methods = ["GET", "POST", "PUT", "DELETE"]

    def rand_template() -> str:
        segs = []
        used = 0
        for i in range(rng.randint(0, 4)):
            roll = rng.random()
            if roll < 0.25:
                segs.append(f"{{p{i}}}")
                used += 1
            elif roll < 0.3:
                segs.append(f"{{rest{i}+}}")
                break
            else:
                segs.append(rng.choice(words[:-1]))
        path = "/" + "/".join(segs)
        return path + ("/" if rng.random() < 0.2 else "")

    for _ in range(40):
        py, nat = create_engine(strict, "python"), create_engine(strict, "native")
        for rid in range(rng.randint(1, 30)):
            method, tmpl = rng.choice(methods), rand_template()
            outcomes = []
            for eng in (py, nat):
                try:
                    eng.add(method, tmpl, rid)
                    outcomes.append("ok")
                except RouteConfigurationError as exc:
                    outcomes.append(exc.code)
            assert outcomes[0] == outcomes[1], (method, tmpl)
        for _ in range(60):
            path = "/" + "/".join(rng.choice(words) for _ in range(rng.randint(0, 5)))
            method = rng.choice([*methods, "HEAD", "PATCH"])
            assert py.match_route(method, path) == nat.match_route(method, path), (method, path)
