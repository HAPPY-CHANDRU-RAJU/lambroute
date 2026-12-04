# Architecture

## Components and dependency direction

```
lambroute/
  application.py        API: wires components, owns no logic of its own
  routing/
    route.py            Route + binding plan (signature analysed once at registration)
    router.py           RouteDecorators (shared decorator surface), Router
    registry.py         RouteRegistry: single source of truth (routing + OpenAPI)
    engine.py           Engine factory + contract; native/pure-Python selection
    _pyengine.py        Pure-Python reference engine (fallback + benchmark baseline)
    dispatcher.py       Argument binding, validation, sync/async invocation, serialization
  adapters/             AWS event <-> Request/Response (Adapter pattern)
  request.py, response.py, datastructures.py
  middleware.py         Chain of Responsibility
  exception_handlers.py MRO-based handler registry + safe defaults
  auth.py, cors.py, validation.py, params.py, config.py
  documentation/        OpenAPI generator, Swagger/ReDoc pages
  testing.py            Event builders + TestClient
  _native (Rust)        NativeRouter
```

Dependencies point inward: `application` → everything; `routing` never
imports `adapters`; nothing in the core imports AWS event structures except
`adapters/`; `validation` imports Pydantic lazily and only if installed.

| Pattern | Where |
|---|---|
| Adapter | `adapters/*` (REST/HTTP v1, HTTP v2) — add ALB etc. via `API(adapters=[...])` |
| Strategy | `ResponseSerializer`, `error_formatter`, `AuthProvider` |
| Registry | `RouteRegistry`, `ExceptionHandlers` |
| Factory | `create_engine`, `AdapterSelector` |
| Chain of Responsibility | `MiddlewareStack` |
| Dependency injection | handler parameters bound from the request; components injected into `API` |

## Python ↔ Rust boundary

Rust owns only path normalisation, template parsing, the route trie, method
matching and parameter extraction. It knows nothing about handlers: routes are
registered as `(method, path, route_id)` and Python keeps `route_id → Route`.

```
NativeRouter(strict_slashes: bool)
  .add(method, path, route_id)        raises RouteDefinitionError(code, message)
  .match_route(method, path) ->
      (route_id, {name: value})       match
      (None, ("GET", "POST", ...))    405 (sorted, unique)
      (None, ())                      404
  .normalize(path) -> str
```

* **One crossing per request** (`match_route`); errors are values, not
  exceptions, on the hot path.
* Definition errors are translated to `RouteConfigurationError` with a stable
  `code` (`invalid_path`, `invalid_method`, `duplicate_route`,
  `conflicting_parameter`) — identical for both engines.
* The release profile keeps `panic = "unwind"` so PyO3 converts any Rust panic
  into a Python exception instead of aborting the process. The matcher has no
  panicking paths (no indexing beyond checked bounds, no `unwrap` on input).
* The routing core compiles without PyO3 (`python` cargo feature off) so it is
  unit-tested with plain `cargo test`.

### Matching semantics

* Paths are normalised: leading `/` ensured, repeated `/` collapsed, trailing
  `/` removed (unless `strict_slashes=True`).
* Per segment: static > `{param}` > `{param+}` (greedy, last segment only,
  matches ≥1 segment). The matcher backtracks, so `/a/{x}/d` matches `/a/b/d`
  even when `/a/b/c` exists.
* `{param}` never matches an empty segment.
* `HEAD` falls back to `GET` (body removed from the response).
* Two templates may not use different parameter names at the same position
  (`/u/{id}` vs `/u/{user_id}/x`) — rejected at registration.

## Request lifecycle

```
Lambda event
  └─ AdapterSelector.select(event)           UnsupportedEventError if unknown
      └─ adapter.to_request(...)             stage/prefix stripped; malformed base64 -> 400
          └─ API.handle(request)
              ├─ registry.match(method, path) (one Rust call)
              ├─ CORS preflight? -> 204/403   (only when no explicit OPTIONS route)
              └─ middleware chain (first added = outermost)
                  └─ endpoint
                      ├─ 404 / 405
                      ├─ authenticate (route.auth or default, unless public) -> request.principal
                      ├─ authorize(request) -> 403
                      ├─ bind + validate args  -> 422 with all errors
                      ├─ call handler (async -> shared event loop)
                      ├─ response_model validation (failure -> logged, generic 500)
                      └─ serializer -> Response
                      (any exception here -> exception handlers -> Response)
          ├─ exception raised by middleware -> exception handlers
          ├─ CORS headers added (also to error responses)
          └─ adapter.to_lambda_response(...)
```

### Error propagation

* Handler, auth and validation exceptions are converted to responses
  **inside** the middleware chain, so every middleware sees a `Response`
  (including 4xx/5xx) and can log/decorate it.
* An exception raised by middleware propagates out of the chain and is
  rendered at the application boundary.
* Custom handlers are resolved by MRO (`@app.exception_handler(Base)` also
  catches subclasses). A handler that itself fails yields a generic 500.
* Unhandled exceptions are logged with traceback to the `lambroute` logger;
  clients receive `{"error": {"code": "internal_error", ...}}` only.

## Async execution model

Sync and `async def` handlers are both supported; `resolve()` stays
synchronous (the Lambda handler contract). Coroutines run on one event loop
per execution environment, created lazily on first use and reused across warm
invocations, so async clients that bind connections to the loop keep working.
`asyncio` is not imported at all for sync-only APIs (≈15 ms cold-start saving).
If `resolve()` is called from inside a running loop (e.g. async tests), the
coroutine runs on a private worker thread. Middleware is synchronous.

## Binding rules

For each handler parameter, in order:

1. annotated `Request` (or unannotated parameter named `request`) → the request
2. explicit marker (`Query()`, `Header()`, `Path()`, `Body()`, default or `Annotated`)
3. name appears in the path template → path parameter
4. Pydantic model annotation (or `request_model` match) → JSON body
5. otherwise → query parameter (`list[...]` collects repeated keys)

`**kwargs` receives path parameters not bound by name. The plan is computed
once at decoration time; signature errors raise `RouteConfigurationError`
immediately. Annotations must be resolvable from the handler's module globals
or closure.
