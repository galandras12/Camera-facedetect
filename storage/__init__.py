"""Adattárolási réteg.

Tervezett felelősség: SQLite + SQLAlchemy adatmodellek (kamerák, események,
személyek, arcok) és a képfájlok mentése a lemezre.

Állapot: interfész vázlat, megvalósítás nélkül (4. fázis).
"""

from storage.database import Database
from storage.file_store import FileStore
from storage.models import Event, FaceRecord, Person

__all__ = ["Database", "Event", "FaceRecord", "FileStore", "Person"]
