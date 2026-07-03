"""FastAPI application entry point: middleware, routers, and static files."""

import logging
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api.agent import router as agent_router
from .api.documents import router as documents_router
from .api.system import router as system_router
from .config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Run startup and shutdown tasks around the application's lifetime."""
    # --- Startup ---
    logger.info("=" * 60)
    logger.info("Starting KubeOwl...")
    logger.info("=" * 60)

    # Create the data directories.
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    settings.chroma_persist_path.mkdir(parents=True, exist_ok=True)
    logger.info("Upload directory: %s", settings.upload_path)
    logger.info("ChromaDB directory: %s", settings.chroma_persist_path)

    # Probe the ChromaDB connection.
    try:
        from .core.indexer import get_collection_count

        logger.info("ChromaDB connected — collection chunk count: %d", get_collection_count())
    except Exception as e:
        logger.error("ChromaDB connection error: %s", e)

    # Log kubectl availability.
    if settings.has_kubeconfig:
        logger.info("kubeconfig found: %s", settings.kubeconfig_path)
    else:
        logger.warning(
            "No kubeconfig found at %s — kubectl queries will fail until a "
            "kubeconfig or an SSH session is configured.",
            settings.kubeconfig_path,
        )
    logger.info("Default LLM provider: %s", settings.default_provider)
    if settings.enable_terminal:
        logger.warning("The web terminal endpoint is ENABLED (kubectl allowlist enforced).")
    logger.info("KubeOwl is ready — http://localhost:8000")
    logger.info("=" * 60)

    yield

    # --- Shutdown ---
    logger.info("Shutting down KubeOwl...")


app = FastAPI(
    title="KubeOwl",
    description=(
        "An agentic RAG system that diagnoses operational problems in "
        "Kubernetes clusters and recommends fixes."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# CORS: origins come from configuration. Credentials are only allowed when the
# origin list is explicit (the '*' + credentials combination is invalid).
_wildcard_origins = "*" in settings.allowed_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=not _wildcard_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def api_key_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Require the ``X-API-Key`` header on /api/* when an API key is configured.

    Disabled when ``API_KEY`` is empty (the default). ``/api/health`` is always
    exempt so container healthchecks keep working.
    """
    path = request.url.path
    if settings.api_key and path.startswith("/api") and path != "/api/health":
        provided = request.headers.get("X-API-Key", "")
        if not secrets.compare_digest(provided, settings.api_key):
            return JSONResponse(status_code=401, content={"detail": "Invalid API key."})
    return await call_next(request)


# Mount the API routers (before static files).
app.include_router(documents_router)
app.include_router(agent_router)
app.include_router(system_router)


frontend_dir = Path(__file__).parent.parent / "frontend"


@app.get("/", response_model=None)
async def serve_index() -> FileResponse | dict:
    """Serve the single-page frontend."""
    index_path = frontend_dir / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"message": "KubeOwl API", "docs": "/docs"}


# Static file mounts for the frontend assets.
if frontend_dir.exists():
    app.mount("/css", StaticFiles(directory=str(frontend_dir / "css")), name="css")
    app.mount("/js", StaticFiles(directory=str(frontend_dir / "js")), name="js")
