"""Endpoint invocation: argument binding, validation, sync/async execution and
return-value serialization."""

from __future__ import annotations

import atexit
import inspect
import threading
from collections.abc import Coroutine
from typing import TYPE_CHECKING, Any

from ..exceptions import RequestValidationError, ResponseValidationError
from ..params import Body
from ..response import Response, ResponseSerializer
from ..validation import PYDANTIC_AVAILABLE, ValidationFailure, is_pydantic_model, validate_with

if TYPE_CHECKING:
    import asyncio

    from ..request import Request
    from .route import ParamSpec, Route

__all__ = ["AsyncRunner", "Dispatcher", "shared_runner"]


class AsyncRunner:
    """Runs coroutines from synchronous Lambda invocations.

    One event loop is created lazily per execution environment and reused
    across warm invocations, so async clients that cache connections on the
    loop keep working between requests. The loop is never closed by the
    framework (the Lambda environment is frozen/destroyed as a whole).

    If called while a loop is already running in this thread (e.g. from an
    async test), the coroutine is executed on a private worker thread.
    """

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()

    def _get_loop(self) -> asyncio.AbstractEventLoop:
        import asyncio

        loop = self._loop
        if loop is None or loop.is_closed():
            with self._lock:
                if self._loop is None or self._loop.is_closed():
                    self._loop = asyncio.new_event_loop()
                loop = self._loop
        return loop

    def run(self, coro: Coroutine[Any, Any, Any]) -> Any:
        # Imported lazily: asyncio costs ~15 ms of cold start for sync-only APIs.
        import asyncio
        import concurrent.futures

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return self._get_loop().run_until_complete(coro)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()

    def close(self) -> None:
        if self._loop is not None and not self._loop.is_closed():
            self._loop.close()
        self._loop = None


_SHARED: AsyncRunner | None = None


def shared_runner() -> AsyncRunner:
    """The process-wide runner (one event loop per Lambda execution environment)."""
    global _SHARED  # noqa: PLW0603
    if _SHARED is None:
        _SHARED = AsyncRunner()
        atexit.register(_SHARED.close)
    return _SHARED


class Dispatcher:
    """Binds request data to handler arguments and invokes the handler."""

    __slots__ = ("_runner", "serializer")

    def __init__(self, serializer: ResponseSerializer, runner: AsyncRunner | None = None) -> None:
        self.serializer = serializer
        self._runner = runner or shared_runner()

    @property
    def runner(self) -> AsyncRunner:
        return self._runner

    # ------------------------------------------------------------------ binding
    def bind(self, route: Route, request: Request) -> dict[str, Any]:
        kwargs: dict[str, Any] = {}
        errors: list[dict[str, Any]] = []
        for spec in route.params:
            kind = spec.kind
            if kind == "request":
                kwargs[spec.name] = request
                continue
            if kind == "path_kwargs":
                bound = {s.alias for s in route.params if s.kind == "path"}
                kwargs.update({k: v for k, v in request.path_params.items() if k not in bound})
                continue
            if kind == "body":
                self._bind_body(spec, route, request, kwargs, errors)
                continue

            raw: Any
            if kind == "path":
                raw = request.path_params.get(spec.alias)
            elif kind == "query":
                raw = (
                    request.query.get_all(spec.alias)
                    if spec.is_sequence
                    else request.query.get(spec.alias)
                )
            else:  # header
                raw = (
                    request.headers.get_all(spec.alias)
                    if spec.is_sequence
                    else request.headers.get(spec.alias)
                )

            if raw is None or (spec.is_sequence and not raw):
                if spec.required:
                    errors.append(
                        {"loc": [kind, spec.alias], "msg": "Field required", "type": "missing"}
                    )
                else:
                    kwargs[spec.name] = spec.default_value()
                continue
            assert spec.coerce is not None
            try:
                kwargs[spec.name] = spec.coerce(raw)
            except ValidationFailure as exc:
                errors.extend({**e, "loc": [kind, spec.alias, *e["loc"]]} for e in exc.errors)

        # request_model declared but not bound to a parameter: validate anyway.
        if route.request_model is not None and not any(s.kind == "body" for s in route.params):
            try:
                request.state["body"] = self._validate_body(route.request_model, request)
            except ValidationFailure as exc:
                errors.extend(exc.errors)

        if errors:
            raise RequestValidationError(errors)
        return kwargs

    @staticmethod
    def _validate_body(model: Any, request: Request) -> Any:
        if not request.body.strip():
            raise ValidationFailure([{"loc": ["body"], "msg": "Field required", "type": "missing"}])
        try:
            return validate_with(model, None, from_json=request.body)
        except ValidationFailure as exc:
            raise ValidationFailure(
                [{**e, "loc": ["body", *e["loc"]]} for e in exc.errors]
            ) from None

    def _bind_body(
        self,
        spec: ParamSpec,
        route: Route,
        request: Request,
        kwargs: dict[str, Any],
        errors: list[dict[str, Any]],
    ) -> None:
        annotation = spec.annotation
        needs_model = is_pydantic_model(annotation) or (
            PYDANTIC_AVAILABLE
            and annotation not in (inspect.Parameter.empty, Any, dict, list, object)
        )
        if not request.body.strip():
            if spec.required:
                errors.append({"loc": ["body"], "msg": "Field required", "type": "missing"})
            else:
                kwargs[spec.name] = spec.default_value()
            return
        if needs_model:
            try:
                kwargs[spec.name] = self._validate_body(annotation, request)
            except ValidationFailure as exc:
                errors.extend(exc.errors)
            return
        marker = spec.marker
        if isinstance(marker, Body) and not marker.media_type.endswith("json"):
            kwargs[spec.name] = request.body
            return
        kwargs[spec.name] = request.json()

    # --------------------------------------------------------------- execution
    def invoke(self, route: Route, request: Request) -> Response:
        kwargs = self.bind(route, request)
        result = route.handler(**kwargs)
        if route.is_async or inspect.isawaitable(result):
            result = self._runner.run(_ensure_coroutine(result))
        return self.to_response(route, request, result)

    def to_response(self, route: Route, request: Request, result: Any) -> Response:
        if isinstance(result, Response):
            return result
        status = route.status_code or 200
        headers: dict[str, str] | None = None
        if isinstance(result, tuple) and 2 <= len(result) <= 3 and isinstance(result[1], int):
            if len(result) == 3:
                result, status, headers = result
            else:
                result, status = result
        if route.response_model is not None and result is not None:
            try:
                result = validate_with(route.response_model, result)
            except ValidationFailure as exc:
                raise ResponseValidationError(exc.errors) from None
        response = self.serializer.serialize(result, status, request, route)
        if headers:
            for key, value in headers.items():
                response.set_header(key, value)
        return response


async def _await(awaitable: Any) -> Any:
    return await awaitable


def _ensure_coroutine(value: Any) -> Coroutine[Any, Any, Any]:
    return value if inspect.iscoroutine(value) else _await(value)
