"""Adatbázis kapcsolat és séma kezelés (interfész vázlat).

Megvalósítás: 4. fázis (SQLAlchemy engine + session, SQLite fájlra).
"""

from __future__ import annotations

from typing import Any

from core.config import StorageConfig


class Database:
    """Az SQLite adatbázis kapcsolatát és a sessionöket kezeli."""

    def __init__(self, config: StorageConfig) -> None:
        self.config = config
        self.database_url = config.database_url

    def connect(self) -> None:
        """Létrehozza az SQLAlchemy engine-t és a session factory-t."""
        raise NotImplementedError("Az adatbázis kezelés a 4. fázisban készül el.")

    def create_schema(self) -> None:
        """Létrehozza a hiányzó táblákat."""
        raise NotImplementedError("Az adatbázis kezelés a 4. fázisban készül el.")

    def session(self) -> Any:
        """Új adatbázis session (context managerként használható)."""
        raise NotImplementedError("Az adatbázis kezelés a 4. fázisban készül el.")
