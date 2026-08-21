"""FastAPI alkalmazás: egy kamera élő képe MJPEG streamként.

Végpontok:

- ``GET /``                      áttekintő oldal az élő képpel
- ``GET /stream/{camera_id}``    MJPEG élőkép (``multipart/x-mixed-replace``)
- ``GET /health``                a stream állapota JSON-ben

A 2. fázisban csak a ``config.yaml`` első kamerája érhető el; a több kamerás
kezelés egy későbbi fázisban jön.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from capture import CameraStream
from core.config import AppConfig
from web.streaming import MEDIA_TYPE, mjpeg_frames

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(config: AppConfig) -> FastAPI:
    """Létrehozza és beállítja a FastAPI alkalmazást.

    :param config: a betöltött konfiguráció
    :returns: a futtatható FastAPI példány
    """
    camera = config.primary_camera()
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """A kamerastream a szerver indulásakor indul, leálláskor leáll."""
        stream = CameraStream(camera, config.capture)
        app.state.camera_stream = stream
        stream.start()
        logger.info(
            "Webes felület kész. Kamera: '%s' | MJPEG: /stream/%s", camera.name, camera.name
        )
        try:
            yield
        finally:
            stream.stop()

    app = FastAPI(title=config.name, version="0.2.0", lifespan=lifespan)
    app.state.config = config
    app.state.camera_config = camera

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def get_stream(app: FastAPI, camera_id: str) -> CameraStream:
        """A kért kamera streamje, vagy 404 beszédes üzenettel."""
        if camera_id != camera.name:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Ismeretlen kamera: '{camera_id}'. Jelenleg csak a config.yaml "
                    f"első kamerája érhető el: '{camera.name}'."
                ),
            )
        stream: CameraStream | None = getattr(app.state, "camera_stream", None)
        if stream is None:
            raise HTTPException(status_code=503, detail="A kamerastream még nem indult el.")
        return stream

    @app.get("/", include_in_schema=False)
    async def index(request: Request):
        """Áttekintő oldal az élő képpel."""
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "app_name": config.name,
                "camera": camera,
                "camera_url": camera.safe_url(),
                "stream_path": f"/stream/{camera.name}",
            },
        )

    @app.get("/stream/{camera_id}")
    async def stream_camera(camera_id: str, request: Request) -> StreamingResponse:
        """A kamera élő képe MJPEG streamként."""
        stream = get_stream(request.app, camera_id)
        return StreamingResponse(
            mjpeg_frames(stream, config.web),
            media_type=MEDIA_TYPE,
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Age": "0",
            },
        )

    @app.get("/health")
    async def health(request: Request) -> dict:
        """A stream állapota: fut-e, kapcsolódik-e, hány képkocka érkezett."""
        stream = get_stream(request.app, camera.name)
        stats = stream.stats
        return {
            "status": "ok" if stats.connected else "disconnected",
            "camera": camera.name,
            "url": camera.safe_url(),
            "running": stream.is_running,
            "connected": stats.connected,
            "fps": round(stats.fps, 1),
            "frames_received": stats.frames_received,
            "reconnects": stats.reconnects,
            "last_error": stats.last_error,
        }

    return app
