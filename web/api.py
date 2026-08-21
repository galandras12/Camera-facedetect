"""Eseménynapló végpontok: lekérdezés, részletek, képek.

- ``GET /api/events``            szűrhető, lapozható esemény lista
- ``GET /api/events/{id}``       egy esemény részletei az arcokkal
- ``GET /api/events/{id}/image`` az eseményhez tartozó kép
- ``GET /api/faces/{id}/image``  egy arc képe
"""

from __future__ import annotations

import logging
from datetime import datetime, time as day_time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from core.config import StorageConfig
from storage.database import Database
from storage.models import Event, FaceEvent

logger = logging.getLogger(__name__)

MAX_PAGE_SIZE = 200


def parse_moment(value: str | None, end_of_day: bool = False) -> datetime | None:
    """Dátum vagy időpont feldolgozása (``2026-08-21`` vagy ISO időbélyeg)."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Érvénytelen dátum: '{value}'. Használj ÉÉÉÉ-HH-NN vagy "
                "ÉÉÉÉ-HH-NNTÓÓ:PP:MM formátumot."
            ),
        ) from None
    # Csak dátum esetén a nap eleje/vége az értelmes határ.
    if len(value.strip()) == 10 and end_of_day:
        return datetime.combine(parsed.date(), day_time.max)
    return parsed


def create_router(database: Database, storage: StorageConfig) -> APIRouter:
    """Az eseménynapló végpontjai a megadott adatbázisra."""
    router = APIRouter(prefix="/api", tags=["events"])
    allowed_roots = tuple(
        path.resolve() for path in (storage.events_dir, storage.faces_dir)
    )

    def serve_image(raw_path: str | None, what: str) -> FileResponse:
        """Képfájl kiszolgálása, a mentési mappákon belülre korlátozva."""
        if not raw_path:
            raise HTTPException(status_code=404, detail=f"Ehhez a(z) {what} nem tartozik kép.")
        path = Path(raw_path).resolve()
        if not any(path.is_relative_to(root) for root in allowed_roots):
            # Csak a konfigurált mentési mappákból szolgálunk ki fájlt.
            raise HTTPException(status_code=403, detail="A kép a mentési mappákon kívül van.")
        if not path.is_file():
            raise HTTPException(status_code=404, detail=f"A kép már nem érhető el: {path.name}")
        return FileResponse(path, media_type="image/jpeg", filename=path.name)

    @router.get("/events")
    async def list_events(
        request: Request,
        camera: str | None = Query(None, description="kamera neve"),
        type: str | None = Query(None, description="objektumtípus, pl. person"),
        person: str | None = Query(None, description="felismert személy neve"),
        date_from: str | None = Query(None, alias="from", description="ettől (ÉÉÉÉ-HH-NN)"),
        date_to: str | None = Query(None, alias="to", description="eddig (ÉÉÉÉ-HH-NN)"),
        page: int = Query(1, ge=1, description="hányadik oldal (1-től)"),
        per_page: int = Query(25, ge=1, le=MAX_PAGE_SIZE, description="oldalankénti elemszám"),
    ) -> dict:
        """Esemény lista szűréssel és lapozással, legfrissebbel az elején."""
        start = parse_moment(date_from)
        end = parse_moment(date_to, end_of_day=True)

        filters = []
        if camera:
            filters.append(Event.camera_id == camera)
        if type:
            filters.append(Event.object_type == type)
        if start:
            filters.append(Event.timestamp >= start)
        if end:
            filters.append(Event.timestamp <= end)
        if person:
            filters.append(Event.faces.any(FaceEvent.person_name == person))

        with database.session() as session:
            total = session.scalar(select(func.count()).select_from(Event).where(*filters)) or 0
            rows = session.scalars(
                select(Event)
                .where(*filters)
                .order_by(Event.timestamp.desc(), Event.id.desc())
                .offset((page - 1) * per_page)
                .limit(per_page)
            ).all()
            items = [event.to_dict() for event in rows]

        return {
            "items": items,
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": (total + per_page - 1) // per_page if total else 0,
            "filters": {
                "camera": camera,
                "type": type,
                "person": person,
                "from": date_from,
                "to": date_to,
            },
        }

    @router.get("/events/summary")
    async def events_summary() -> dict:
        """Összesítés: darabszám kameránként és típusonként."""
        with database.session() as session:
            total = session.scalar(select(func.count()).select_from(Event)) or 0
            by_camera = dict(
                session.execute(
                    select(Event.camera_id, func.count()).group_by(Event.camera_id)
                ).all()
            )
            by_type = dict(
                session.execute(
                    select(Event.object_type, func.count()).group_by(Event.object_type)
                ).all()
            )
            by_person = dict(
                session.execute(
                    select(FaceEvent.person_name, func.count()).group_by(FaceEvent.person_name)
                ).all()
            )
            latest = session.scalars(
                select(Event).order_by(Event.timestamp.desc(), Event.id.desc()).limit(1)
            ).first()

        return {
            "total": total,
            "by_camera": by_camera,
            "by_type": by_type,
            "by_person": by_person,
            "latest": latest.to_dict() if latest else None,
        }

    @router.get("/events/{event_id}")
    async def get_event(event_id: int) -> dict:
        """Egy esemény részletei a hozzá tartozó arcokkal és képpel."""
        with database.session() as session:
            event = session.get(Event, event_id)
            if event is None:
                raise HTTPException(status_code=404, detail=f"Nincs ilyen esemény: {event_id}")
            return event.to_dict(include_faces=True)

    @router.get("/events/{event_id}/image")
    async def get_event_image(event_id: int) -> FileResponse:
        """Az eseményhez tartozó kép."""
        with database.session() as session:
            event = session.get(Event, event_id)
            if event is None:
                raise HTTPException(status_code=404, detail=f"Nincs ilyen esemény: {event_id}")
            image_path = event.image_path
        return serve_image(image_path, "eseményhez")

    @router.get("/faces/{face_id}/image")
    async def get_face_image(face_id: int) -> FileResponse:
        """Egy felismert arc mentett képe."""
        with database.session() as session:
            face = session.get(FaceEvent, face_id)
            if face is None:
                raise HTTPException(status_code=404, detail=f"Nincs ilyen arc esemény: {face_id}")
            image_path = face.image_path
        return serve_image(image_path, "archoz")

    return router
