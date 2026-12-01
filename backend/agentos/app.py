"""AgentOS local backend: a FastAPI app bound to 127.0.0.1 and guarded by a per-launch session token.

The Electron main process generates the token at every launch, passes it in AGENTOS_TOKEN, and sends it in the
X-AgentOS-Token header on every request. The renderer never sees it. Every route, including unknown ones,
answers 401 without it.
"""
from __future__ import annotations

import hmac
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

VERSION = "0.1.0"
TOKEN_HEADER = "x-agentos-token"
MIN_TOKEN_LENGTH = 32
DEFAULT_PORT = 8765
LOOPBACK = "127.0.0.1"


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


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="AgentOS backend", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None)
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

    return app
