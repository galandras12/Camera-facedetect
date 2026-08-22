"""FastAPI alkalmazás: az összes konfigurált kamera élő képe rácsos nézetben.

Végpontok:

- ``GET /``                      áttekintő oldal, kameránként egy csempével
- ``GET /stream/{camera_id}``    MJPEG élőkép (``multipart/x-mixed-replace``)
- ``GET /health``                minden kamera és a detektálás állapota JSON-ben
- ``GET /api/events``            eseménynapló szűréssel és lapozással
- ``GET /api/events/{id}``       egy esemény részletei a képével

A kamerák és a detektáló szálak a szerver indulásakor egyszerre indulnak, és
a szerver leállásakor (Ctrl+C) rendezetten leállnak.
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
from detection import DetectionPipeline, draw_overlay
from detection.pipeline import DetectorFactory, default_detector_factory
from storage import Database, EventLogger, FileStore
from web.api import create_router
from web.streaming import MEDIA_TYPE, mjpeg_frames

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(
    config: AppConfig,
    detector_factory: "DetectorFactory | None" = None,
    recognizer_factory=None,
) -> FastAPI:
    """Létrehozza és beállítja a FastAPI alkalmazást.

    :param config: a betöltött konfiguráció
    :param detector_factory: felülírható detektor gyár (teszteléshez)
    :param recognizer_factory: felülírható arcfelismerő gyár (teszteléshez)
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
    database = Database(config.storage)

    def annotate_for_event(image, detections, faces):
        """Az esemény-képre ugyanazok a keretek kerülnek, mint az élő képre."""
        return draw_overlay(image, detections, faces, config.detection, config.faces)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """A kamerák és a detektáló szálak indítása, majd rendezett leállítása."""
        manager = CameraManager(cameras, config.capture)
        event_logger = None
        if config.storage.save_events:
            # Az adatbázis fájl és a séma induláskor létrejön, ha még nincs.
            database.connect().create_schema()
            event_logger = EventLogger(
                database, config.storage, FileStore(config.storage, config.web.jpeg_quality)
            )

        # A pipeline a kamerák FrameStore-jára iratkozik fel, kameránként
        # külön sorral - így a modell futása nem lassítja a stream olvasását.
        pipeline = DetectionPipeline.from_app_config(
            config,
            [camera.name for camera in cameras],
            manager.store,
            detector_factory=detector_factory or default_detector_factory,
            recognizer_factory=recognizer_factory,
            event_logger=event_logger,
            annotate=annotate_for_event,
        )
        app.state.manager = manager
        app.state.pipeline = pipeline
        app.state.event_logger = event_logger

        manager.start_all()
        pipeline.start_all()
        logger.info(
            "Webes felület kész. Kamerák (%d): %s", len(manager), ", ".join(manager.names)
        )
        try:
            yield
        finally:
            # Ctrl+C esetén is lefut: minden szál rendezetten leáll.
            logger.info("Leállítás: detektáló és kameraszálak zárása...")
            pipeline.stop_all()
            manager.stop_all()
            database.dispose()

    app = FastAPI(title=config.name, version="0.3.0", lifespan=lifespan)
    app.state.config = config

    app.state.database = database

    def camera_status() -> dict:
        """A kamerák állapota a statisztikákhoz (a router ezt hívja)."""
        manager = getattr(app.state, "manager", None)
        if manager is None:
            return {"active": 0, "total": len(cameras), "names": [c.name for c in cameras]}
        return {
            "active": sum(1 for stream in manager.streams() if stream.is_connected),
            "total": len(manager),
            "names": manager.names,
        }

    app.include_router(create_router(database, config.storage, camera_status))

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def get_pipeline(request: Request) -> DetectionPipeline | None:
        return getattr(request.app.state, "pipeline", None)

    def make_overlay(request: Request, camera_id: str):
        """Rátét, ami a friss felismeréseket (objektumok + arcok) rajzolja ki."""
        pipeline = get_pipeline(request)
        if pipeline is None or not pipeline.enabled:
            return None
        if not config.detection.draw_boxes and not config.faces.draw_boxes:
            return None

        def overlay(image):
            result = pipeline.fresh(camera_id)
            if result is None or (not result.detections and not result.faces):
                return image
            return draw_overlay(
                image, result.detections, result.faces, config.detection, config.faces
            )

        return overlay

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
                "events_page_size": config.web.events_page_size,
                "unknown_alert_minutes": config.web.unknown_alert_minutes,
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
            mjpeg_frames(manager.get(camera_id), config.web, overlay=make_overlay(request, camera_id)),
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
        pipeline = get_pipeline(request)
        cameras_status = []
        for stream in manager.streams():
            stats = stream.stats
            item = {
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
            if pipeline is not None and pipeline.enabled:
                item["detection"] = _detection_status(pipeline, stream.name)
            cameras_status.append(item)

        connected = sum(1 for item in cameras_status if item["connected"])
        return {
            "status": "ok" if connected == len(cameras_status) else "degraded",
            "cameras_total": len(cameras_status),
            "cameras_connected": connected,
            "detection_enabled": bool(pipeline is not None and pipeline.enabled),
            "detection_classes": list(config.detection.classes),
            "faces_enabled": bool(
                pipeline is not None and pipeline.enabled and config.faces.enabled
            ),
            "known_people": _known_people(pipeline),
            "events": _event_log_status(request),
            "cameras": cameras_status,
        }

    return app


def _detection_status(pipeline: DetectionPipeline, camera_name: str) -> dict:
    """Egy kamera detektálási állapota a /health válaszhoz."""
    stats = pipeline.stats().get(camera_name)
    result = pipeline.latest(camera_name)
    status: dict = {
        "running": bool(stats and stats.running),
        "model_loaded": bool(stats and stats.model_loaded),
        "frames_processed": stats.frames_processed if stats else 0,
        "frames_skipped": stats.frames_skipped if stats else 0,
        "average_ms": round(stats.average_ms, 1) if stats else 0.0,
        "errors": stats.errors if stats else 0,
        "last_error": stats.last_error if stats else None,
    }
    if result is not None:
        status["faces"] = {
            "known": result.known_names,
            "unknown": result.unknown_faces,
            "total": len(result.faces),
        }
        status["objects"] = result.summary()
        status["detections"] = [
            {
                "label": detection.label,
                "confidence": round(detection.confidence, 3),
                "category": detection.category,
                "bbox": list(detection.bbox),
            }
            for detection in result.detections
        ]
        status["age_seconds"] = round(result.age_seconds, 1)
    else:
        status["objects"] = {}
        status["detections"] = []
        status["faces"] = {"known": [], "unknown": 0, "total": 0}
    if stats is not None:
        status["faces_processed"] = {
            "enabled": stats.faces_enabled,
            "found": stats.faces_found,
            "known": stats.known_faces,
            "unknown": stats.unknown_faces,
            "last_error": stats.last_face_error,
        }
    return status


def _known_people(pipeline: "DetectionPipeline | None") -> list[str]:
    """A regisztrált (ismert) személyek nevei, ha az arcfelismerés fut."""
    if pipeline is None:
        return []
    for worker in getattr(pipeline, "_workers", {}).values():
        recognizer = worker.face_recognizer
        if recognizer is not None and recognizer.is_loaded:
            return recognizer.known_names
    return []


def _event_log_status(request: Request) -> dict:
    """Az eseménynapló állapota a /health válaszhoz."""
    logger_instance: EventLogger | None = getattr(request.app.state, "event_logger", None)
    if logger_instance is None:
        return {"enabled": False}
    stats = logger_instance.stats
    return {
        "enabled": True,
        "written": stats.events_written,
        "faces_written": stats.faces_written,
        "skipped": stats.events_skipped,
        "errors": stats.errors,
        "last_error": stats.last_error,
        "cooldown_seconds": logger_instance.config.event_cooldown_seconds,
    }
