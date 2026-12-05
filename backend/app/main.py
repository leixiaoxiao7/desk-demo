"""FastAPI application entry point."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import http, ws
from app.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    # Startup
    yield
    # Shutdown
    await ws.shutdown_registry()


app = FastAPI(title="VoiceDesk", lifespan=lifespan)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    """Health check endpoint per §13.6."""
    from app.deps import get_deps

    deps = get_deps()

    # Get provider names from deps
    providers = {
        "asr": deps.asr.name if hasattr(deps.asr, "name") else "unknown",
        "llm": deps.llm.name if hasattr(deps.llm, "name") else "unknown",
        "tts": deps.tts.name if hasattr(deps.tts, "name") else "unknown",
        "memory": settings.memory_backend,
    }

    # Get kb_chunks
    kb_chunks = None
    if deps.knowledge_index is not None and deps.knowledge_index.chunks is not None:
        kb_chunks = len(deps.knowledge_index.chunks)

    return {
        "status": "ok",
        "providers": providers,
        "memory_backend": settings.memory_backend,
        "langgraph": settings.use_langgraph,
        "kb_chunks": kb_chunks,
    }


# Mount WebSocket route
app.include_router(ws.router)

# Mount HTTP API routes
app.include_router(http.router)

# Mount smoke test page
@app.get("/smoke")
async def smoke_test():
    """Serve smoke test page."""
    smoke_html = Path(__file__).parent.parent / "static" / "smoke.html"
    return FileResponse(smoke_html)


# Mount frontend static files LAST (catches all remaining routes)
# IMPORTANT: This must come after all API routes to avoid blocking them
if settings.serve_frontend:
    frontend_dist = Path(__file__).parent.parent.parent / "frontend" / "dist"
    if frontend_dist.exists():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="static")
