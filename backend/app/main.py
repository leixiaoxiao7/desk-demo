"""FastAPI application entry point."""
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from app.config import settings

app = FastAPI(title="VoiceDesk")


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "ok"}


# Mount frontend static files if enabled
if settings.serve_frontend:
    frontend_dist = Path(__file__).parent.parent.parent / "frontend" / "dist"
    if frontend_dist.exists():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="static")
