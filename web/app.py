"""FastAPI alkalmazás: az összes konfigurált kamera élő képe rácsos nézetben.

Végpontok:

- ``GET /``                      áttekintő oldal, kameránként egy csempével
- ``GET /stream/{camera_id}``    MJPEG élőkép (``multipart/x-mixed-replace``)
- ``GET /health``                minden kamera állapota JSON-ben

A kamerák a szerver indulásakor egyszerre indulnak, és a szerver leállásakor
(Ctrl+C) rendezetten leállnak.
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

from capture import CameraManager
from core.config import AppConfig, ConfigError
from web.streaming import MEDIA_TYPE, mjpeg_frames

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(config: AppConfig) -> FastAPI:
    """Létrehozza és beállítja a FastAPI alkalmazást.

    :param config: a betöltött konfiguráció
    :returns: a futtatható FastAPI példány
    :raises ConfigError: ha egyetlen engedélyezett kamera sincs
    """
    cameras = config.enabled_cameras()
    if not cameras:
        raise ConfigError(
            "Egyetlen engedélyezett kamera sincs a konfigurációban. "
            "Állítsd legalább az egyik kamera 'enabled' értékét true-ra."
        )
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """A kamerák a szerver indulásakor indulnak, leálláskor leállnak."""
        manager = CameraManager(cameras, config.capture)
        app.state.manager = manager
        manager.start_all()
        logger.info(
            "Webes felület kész. Kamerák (%d): %s", len(manager), ", ".join(manager.names)
        )
        try:
            yield
        finally:
            # Ctrl+C esetén is lefut: minden kameraszál rendezetten leáll.
            logger.info("Leállítás: kameraszálak zárása...")
            manager.stop_all()

    app = FastAPI(title=config.name, version="0.3.0", lifespan=lifespan)
    app.state.config = config

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def get_manager(request: Request) -> CameraManager:
        manager: CameraManager | None = getattr(request.app.state, "manager", None)
        if manager is None:
            raise HTTPException(status_code=503, detail="A kamerák még nem indultak el.")
        return manager

    @app.get("/", include_in_schema=False)
    async def index(request: Request):
        """Áttekintő oldal: minden kamera egy-egy csempeként."""
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "app_name": config.name,
                "cameras": [
                    {
                        "name": camera.name,
                        "description": camera.description,
                        "url": camera.safe_url(),
                        "stream_path": f"/stream/{camera.name}",
                    }
                    for camera in cameras
                ],
            },
        )

    @app.get("/stream/{camera_id}")
    async def stream_camera(camera_id: str, request: Request) -> StreamingResponse:
        """Egy kamera élő képe MJPEG streamként."""
        manager = get_manager(request)
        if camera_id not in manager:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Ismeretlen kamera: '{camera_id}'. "
                    f"Elérhető kamerák: {', '.join(manager.names)}."
                ),
            )
        return StreamingResponse(
            mjpeg_frames(manager.get(camera_id), config.web),
            media_type=MEDIA_TYPE,
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Age": "0",
            },
        )

    @app.get("/health")
    async def health(request: Request) -> dict:
        """Minden kamera állapota: kapcsolódás, FPS, képkockaszám, hibák."""
        manager = get_manager(request)
        cameras_status = []
        for stream in manager.streams():
            stats = stream.stats
            cameras_status.append(
                {
                    "camera": stream.name,
                    "description": stream.camera.description,
                    "url": stream.camera.safe_url(),
                    "running": stream.is_running,
                    "connected": stats.connected,
                    "fps": round(stats.fps, 1),
                    "frames_received": stats.frames_received,
                    "reconnects": stats.reconnects,
                    "last_error": stats.last_error,
                }
            )
        connected = sum(1 for item in cameras_status if item["connected"])
        return {
            "status": "ok" if connected == len(cameras_status) else "degraded",
            "cameras_total": len(cameras_status),
            "cameras_connected": connected,
            "cameras": cameras_status,
        }

    return app
