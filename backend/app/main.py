"""FastAPI application entry point."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import http, ws, staff
from app.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    # Startup
    from app.deps import get_deps

    # Initialize database schema
    deps = get_deps()
    await deps.repo.initialize()

    if settings.enable_filler:
        await presynthesize_templates()
    yield
    # Shutdown
    await ws.shutdown_registry()


async def presynthesize_templates():
    """Pre-synthesize fixed templates on startup when enable_filler is True.

    Synthesizes templates: greeting, filler_checking, abstain, memory_none,
    decline_medical_advice, decline_out_of_scope, handoff_requested
    across langs: yue, en, zh

    Failures log warning and continue (never block startup).
    """
    import logging
    from app.deps import get_deps
    from app.agent import templates
    from app.voice import speech

    logger = logging.getLogger(__name__)

    template_keys = [
        "greeting",
        "filler_checking",
        "abstain",
        "memory_none",
        "decline_medical_advice",
        "decline_out_of_scope",
        "handoff_requested",
    ]
    langs = ["yue", "en", "zh"]

    deps = get_deps()

    for key in template_keys:
        for lang in langs:
            try:
                # Render template to get spoken text
                display_text, spoken_text = templates.render(key, lang, {}, {})

                # Get voice for this lang
                voice_map = {
                    "yue": deps.settings.tts_voice_yue,
                    "en": deps.settings.tts_voice_en,
                    "zh": deps.settings.tts_voice_zh,
                }
                voice = voice_map[lang]

                # Synthesize
                audio = await deps.tts.synthesize(spoken_text, lang, voice)

                # Store in cache
                speech.PRESYNTH_CACHE[(key, lang)] = audio

                logger.info(f"Pre-synthesized template: {key}/{lang}")

            except Exception as e:
                logger.warning(f"Failed to pre-synthesize {key}/{lang}: {e}")
                # Continue to next template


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

# Mount staff API routes
app.include_router(staff.router)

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
