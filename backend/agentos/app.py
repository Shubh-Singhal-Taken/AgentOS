"""AgentOS local backend: a FastAPI app bound to 127.0.0.1 and guarded by a per-launch session token.

The Electron main process generates the token at every launch, passes it in AGENTOS_TOKEN, and sends it in the
X-AgentOS-Token header on every request. The renderer never sees it. Every route, including unknown ones,
answers 401 without it. All errors use the envelope {ok: false, error: {class, message}}.
"""
from __future__ import annotations

import hmac
import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from agentos.api import PROFILE_HEADER, ApiError, router
from agentos.api_activity import activity_router
from agentos.api_brief import brief_router
from agentos.api_graph import graph_router
from agentos.api_memory import memory_router
from agentos.api_settings import settings_router
from agentos.api_stats import stats_router
from agentos.api_threads import threads_router
from agentos.brief import BriefDeps, BriefRunner
from agentos.memory.threads import ThreadStore
from agentos.orchestration.states import InvalidTransition
from agentos.services import AppServices

VERSION = "0.1.0"
TOKEN_HEADER = "x-agentos-token"
MIN_TOKEN_LENGTH = 32
DEFAULT_PORT = 8765
LOOPBACK = "127.0.0.1"
MAX_VALIDATION_DETAILS = 3

__all__ = ["PROFILE_HEADER", "TOKEN_HEADER", "VERSION", "Settings", "create_app"]

log = logging.getLogger("agentos")


@dataclass(frozen=True)
class Settings:
    token: str
    port: int = DEFAULT_PORT
    host: str = LOOPBACK  # never configurable: the service must not be reachable from the network

    @classmethod
    def from_env(cls) -> Settings:
        token = os.environ.get("AGENTOS_TOKEN", "")
        if len(token) < MIN_TOKEN_LENGTH:
            raise RuntimeError(f"AGENTOS_TOKEN must be set by the desktop app (at least {MIN_TOKEN_LENGTH} characters)")
        return cls(token=token, port=int(os.environ.get("AGENTOS_PORT", str(DEFAULT_PORT))))


def error_response(status: int, error_class: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"ok": False, "error": {"class": error_class, "message": message}})


def _validation_message(exc: RequestValidationError) -> str:
    parts = []
    for err in exc.errors()[:MAX_VALIDATION_DETAILS]:
        field = ".".join(str(p) for p in err.get("loc", ()) if p not in ("body", "query", "path"))
        parts.append(f"{field}: {err.get('msg', 'invalid')}" if field else str(err.get("msg", "invalid")))
    return "; ".join(parts) or "The request was not valid."


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status, exc.error_class, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(422, "validation", _validation_message(exc))

    @app.exception_handler(InvalidTransition)
    async def state_conflict(_: Request, exc: InvalidTransition) -> JSONResponse:
        return error_response(409, "conflict", f"{exc} Refresh to see the run's current state.")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        error_class = "not_found" if exc.status_code == 404 else "http"
        return error_response(exc.status_code, error_class, str(exc.detail))

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return error_response(500, "internal", "Something went wrong in the AgentOS backend. Details are in its log.")


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    app.state.brief.stop()
    app.state.services.engine.shutdown()


def create_app(settings: Settings, services: AppServices | None = None) -> FastAPI:
    app = FastAPI(title="AgentOS backend", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=_lifespan)
    app.state.services = services or AppServices.default()
    recovered = app.state.services.planning.recover_interrupted()
    if recovered:
        log.warning("Marked %d run(s) interrupted while planning as failed.", recovered)
    resumed = app.state.services.engine.resume_interrupted()
    if resumed:
        log.warning("Resumed %d run(s) interrupted by the last shutdown.", resumed)
    _purge_expired_threads(app.state.services)
    app.state.services.engine.start_background()
    app.state.brief = _brief_runner(app.state.services)
    expected = settings.token.encode()

    @app.middleware("http")
    async def require_session_token(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        supplied = request.headers.get(TOKEN_HEADER, "").encode()
        if not hmac.compare_digest(supplied, expected):
            return error_response(401, "auth", "Missing or invalid session token.")
        return await call_next(request)

    @app.get("/health")
    async def health() -> dict[str, object]:
        return {"ok": True, "data": {"status": "ok", "version": VERSION}}

    _register_error_handlers(app)
    app.include_router(router)
    app.include_router(settings_router)
    app.include_router(memory_router)
    app.include_router(activity_router)
    app.include_router(threads_router)
    app.include_router(stats_router)
    app.include_router(brief_router)
    app.include_router(graph_router)
    return app


def _brief_runner(services: AppServices) -> BriefRunner:
    """The morning brief scheduler. Tests drive the engine synchronously and call the runner themselves."""
    background = not services.engine.synchronous
    runner = BriefRunner(BriefDeps(services.db, services.audit, services.profiles, services.planning, services.engine),
                         background=background)
    if background:
        runner.start()
    return runner


def _purge_expired_threads(services: AppServices) -> None:
    """Conversation turns are working memory: those older than a week go at start-up (two indexed deletes)."""
    try:
        ThreadStore(services.db).purge_expired()
    except Exception:  # start-up must not fail over housekeeping; the next start tries again
        log.exception("Could not remove expired conversation turns.")
