"""GraphEye FastAPI application."""

from __future__ import annotations

import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib import resources
from pathlib import Path

import networkx as nx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

from .events import RevisionHub
from .routes import create_router
from .store import GraphStore
from .version import __version__

# Resolve the static directory: works both for a regular install and from source.
# resources.files() does not yield a real path inside a zip package, so fall back to Path(__file__).
try:
    _res_static = resources.files("grapheye") / "static"
    _res_path = os.fspath(_res_static) if hasattr(_res_static, "__fspath__") else str(_res_static)
    STATIC_DIR = _res_path if os.path.isdir(_res_path) else str(Path(__file__).parent / "static")
except Exception:
    STATIC_DIR = str(Path(__file__).parent / "static")

TOKEN_COOKIE = "grapheye_token"


def _token_from_request(request: Request) -> str | None:
    header = request.headers.get("x-grapheye-token")
    if header:
        return header
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    cookie = request.cookies.get(TOKEN_COOKIE)
    if cookie:
        return cookie
    return request.query_params.get("token")


def _valid_token(supplied: str | None, expected: str) -> bool:
    return bool(supplied) and secrets.compare_digest(str(supplied), expected)


def create_app(
    graph: nx.Graph | None = None,
    *,
    history_limit: int = 100,
    token: str | None = None,
    title: str = "GraphEye",
) -> FastAPI:
    """Create a FastAPI application on top of the given networkx graph.

    The graph is not copied: all edits from the browser mutate it directly.
    token is an optional shared secret for /api/*; opening
    ``/?token=...`` stores it in an HttpOnly cookie.
    """
    store = GraphStore(graph, history_limit=history_limit)
    hub = RevisionHub(store)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        # Close SSE streams so Ctrl+C does not wait for open browser tabs.
        hub.shutdown()

    # FastAPI >= 0.165 включает native OpenTelemetry-телеметрию, которая
    # падает при несовпадении версий opentelemetry (get_logger signature).
    # Библиотеке она не нужна — отключаем, с fallback для старых FastAPI.
    try:
        app = FastAPI(
            title=title,
            version=__version__,
            lifespan=lifespan,
            telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False},
        )
    except TypeError:
        app = FastAPI(title=title, version=__version__, lifespan=lifespan)
    app.state.store = store
    app.state.hub = hub
    app.state.graph = store.graph
    app.state.token = token
    app.include_router(create_router(store, hub, app))

    if token:
        expected = str(token)

        @app.middleware("http")
        async def auth_middleware(request: Request, call_next):
            path = request.url.path
            if path == "/" and "token" in request.query_params:
                supplied = request.query_params.get("token")
                if not _valid_token(supplied, expected):
                    return JSONResponse({"detail": "Invalid token"}, status_code=401)
                response = RedirectResponse(url="/", status_code=303)
                response.set_cookie(
                    TOKEN_COOKIE,
                    expected,
                    httponly=True,
                    samesite="lax",
                    secure=request.url.scheme == "https",
                )
                return response
            if path.startswith("/api/"):
                if not _valid_token(_token_from_request(request), expected):
                    return JSONResponse({"detail": "GraphEye token required"}, status_code=401)
            return await call_next(request)

    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def static_cache_middleware(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/static/vendor/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    static_dir = str(STATIC_DIR)
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/health", include_in_schema=False)
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(os.path.join(static_dir, "index.html"))

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        return FileResponse(os.path.join(static_dir, "favicon.svg"), media_type="image/svg+xml")

    return app
