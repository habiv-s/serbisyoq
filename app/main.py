"""FastAPI application entrypoint for SerbisyoQ (Python + Jinja2 + SQLite)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import APP_DIR, settings
from app.db import current_path, init_db
from app.routers import admin, monitor, portal, ws
from app.services.queue_engine import queue_engine
from app.services.realtime import hub


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    queue_engine.hydrate()
    hub.loop = asyncio.get_running_loop()
    print(f"[SerbisyoQ] SQLite ready at {current_path()} | QueueEngine hydrated.")
    yield
    hub.loop = None


app = FastAPI(
    title="SerbisyoQ — PESO Queue Management System",
    version="2.0.0",
    lifespan=lifespan,
)

STATIC_DIR = APP_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(portal.router)
app.include_router(monitor.router)
app.include_router(admin.router)
app.include_router(ws.router)


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / "img" / "sq_logo_light.svg", media_type="image/svg+xml")


@app.get("/api/health")
def health_check() -> dict:
    return {
        "status": "ok",
        "service": "serbisyoq-python",
        "database": str(current_path()),
    }
