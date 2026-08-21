"""SQLAlchemy adatmodellek az eseménynaplóhoz.

Két tábla van:

- ``events``: egy-egy megfigyelt esemény (kamera, időpont, objektumtípus,
  magabiztosság, a mentett kép útvonala)
- ``face_events``: az eseményhez tartozó arcok (név vagy ``unknown``, kép)

A séma verziója a ``schema_version`` táblában van, hogy az ``init_db.py``
össze tudja hasonlítani a kóddal.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

SCHEMA_VERSION = 1
UNKNOWN_PERSON = "unknown"


class Base(DeclarativeBase):
    """Az adatmodellek közös őse."""


class Event(Base):
    """Egy megfigyelt esemény: mit látott melyik kamera és mikor."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    camera_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.now, index=True
    )
    object_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)

    faces: Mapped[list["FaceEvent"]] = relationship(
        back_populates="event",
        cascade="all, delete-orphan",
        order_by="FaceEvent.id",
        lazy="selectin",
    )

    # A leggyakoribb lekérdezés: egy kamera eseményei idő szerint visszafelé.
    __table_args__ = (Index("ix_events_camera_time", "camera_id", "timestamp"),)

    def __repr__(self) -> str:  # pragma: no cover - csak hibakereséshez
        return (
            f"<Event {self.id} {self.camera_id} {self.object_type} "
            f"{self.confidence:.2f} {self.timestamp:%Y-%m-%d %H:%M:%S}>"
        )

    def to_dict(self, include_faces: bool = False) -> dict:
        """JSON-ba illő szótár a webes végpontokhoz."""
        data = {
            "id": self.id,
            "camera_id": self.camera_id,
            "timestamp": self.timestamp.isoformat(timespec="seconds"),
            "object_type": self.object_type,
            "confidence": round(self.confidence, 3),
            "image_path": self.image_path,
            "image_url": f"/api/events/{self.id}/image" if self.image_path else None,
            "face_count": len(self.faces),
        }
        if include_faces:
            data["faces"] = [face.to_dict() for face in self.faces]
        return data


class FaceEvent(Base):
    """Egy eseményhez tartozó arc: ismert személy neve vagy ``unknown``."""

    __tablename__ = "face_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True
    )
    person_name: Mapped[str] = mapped_column(
        String(128), nullable=False, default=UNKNOWN_PERSON, index=True
    )
    similarity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)

    event: Mapped[Event] = relationship(back_populates="faces")

    @property
    def is_known(self) -> bool:
        return self.person_name != UNKNOWN_PERSON

    def __repr__(self) -> str:  # pragma: no cover - csak hibakereséshez
        return f"<FaceEvent {self.id} event={self.event_id} {self.person_name}>"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "event_id": self.event_id,
            "person_name": self.person_name,
            "is_known": self.is_known,
            "similarity": round(self.similarity, 3),
            "image_path": self.image_path,
            "image_url": f"/api/faces/{self.id}/image" if self.image_path else None,
        }


class SchemaVersion(Base):
    """A séma verziója - az init_db.py ezt hasonlítja össze a kóddal."""

    __tablename__ = "schema_version"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )


# A Person modell a korábbi fázisokból: az ismert arcok jelenleg a
# faces/known/ mappában laknak, adatbázisba akkor kerülnek, ha a webes
# felületről is kezelhetők lesznek.
__all__ = ["Base", "Event", "FaceEvent", "SchemaVersion", "SCHEMA_VERSION", "UNKNOWN_PERSON"]
