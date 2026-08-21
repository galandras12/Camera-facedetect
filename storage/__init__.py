"""Adattárolási réteg.

Felelősség: SQLite + SQLAlchemy adatmodellek (események, arcok), az
eseménynapló írása debounce logikával, és a képfájlok mentése a lemezre.
"""

from storage.database import Database, DatabaseError
from storage.event_log import EventLogger
from storage.file_store import FileStore
from storage.models import (
    SCHEMA_VERSION,
    UNKNOWN_PERSON,
    Base,
    Event,
    FaceEvent,
    SchemaVersion,
)

__all__ = [
    "SCHEMA_VERSION",
    "UNKNOWN_PERSON",
    "Base",
    "Database",
    "DatabaseError",
    "Event",
    "EventLogger",
    "FaceEvent",
    "FileStore",
    "SchemaVersion",
]
