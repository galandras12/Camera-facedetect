"""Adatbázis kapcsolat és séma kezelés (SQLite + SQLAlchemy).

Az adatbázis fájl és a mappája induláskor automatikusan létrejön, ha még
nincs meg. A kapcsolat több szálból is használható: a kamerák detektáló
szálai írnak, a webes végpontok olvasnak.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from urllib.parse import urlparse

from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from core.config import StorageConfig
from storage.models import SCHEMA_VERSION, Base, SchemaVersion

logger = logging.getLogger(__name__)


class DatabaseError(RuntimeError):
    """Az adatbázis nem érhető el vagy a művelet meghiúsult."""


def sqlite_path(database_url: str) -> Path | None:
    """Az SQLite fájl útvonala az URL-ből (memória adatbázisnál ``None``).

    Az SQLAlchemy jelölésében a ``sqlite:///utvonal.db`` relatív, a
    ``sqlite:////abszolut/utvonal.db`` pedig abszolút útvonalat jelent -
    a különbség pontosan egy perjel, ezért csak egyet vágunk le.
    """
    if not database_url.startswith("sqlite"):
        return None
    raw = urlparse(database_url).path[1:]
    if not raw or raw == ":memory:":
        return None
    return Path(raw)


class Database:
    """Az SQLite adatbázis kapcsolatát és a sessionöket kezeli."""

    def __init__(self, config: StorageConfig) -> None:
        self.config = config
        self.database_url = config.database_url
        self._engine: Engine | None = None
        self._session_factory: sessionmaker[Session] | None = None

    # -- kapcsolat ----------------------------------------------------------
    @property
    def is_connected(self) -> bool:
        return self._engine is not None

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            raise DatabaseError("Az adatbázis nincs csatlakoztatva (hívd a connect()-et).")
        return self._engine

    @property
    def file_path(self) -> Path | None:
        return sqlite_path(self.database_url)

    def connect(self) -> "Database":
        """Létrehozza az engine-t és a session factory-t (idempotens)."""
        if self._engine is not None:
            return self

        path = self.file_path
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)

        try:
            self._engine = create_engine(
                self.database_url,
                future=True,
                # A detektáló szálak írnak, a webes végpontok olvasnak.
                connect_args={"check_same_thread": False}
                if self.database_url.startswith("sqlite")
                else {},
            )
            if self.database_url.startswith("sqlite"):
                _enable_sqlite_pragmas(self._engine)
            self._session_factory = sessionmaker(bind=self._engine, expire_on_commit=False)
        except SQLAlchemyError as error:
            raise DatabaseError(
                f"Az adatbázis megnyitása sikertelen ({self.database_url}): {error}"
            ) from error

        logger.info("Adatbázis: %s", path or self.database_url)
        return self

    def dispose(self) -> None:
        """Lezárja a kapcsolatokat (a szerver leállásakor)."""
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None
            self._session_factory = None

    # -- séma ---------------------------------------------------------------
    def create_schema(self) -> "Database":
        """Létrehozza a hiányzó táblákat, és rögzíti a séma verzióját."""
        self.connect()
        try:
            Base.metadata.create_all(self.engine)
        except SQLAlchemyError as error:
            raise DatabaseError(f"A séma létrehozása sikertelen: {error}") from error

        with self.session() as session:
            current = session.scalars(select(SchemaVersion).limit(1)).first()
            if current is None:
                session.add(SchemaVersion(version=SCHEMA_VERSION))
            elif current.version != SCHEMA_VERSION:
                current.version = SCHEMA_VERSION
        return self

    def schema_version(self) -> int | None:
        """Az adatbázisban tárolt sémaverzió, vagy ``None``, ha nincs."""
        self.connect()
        if not inspect(self.engine).has_table(SchemaVersion.__tablename__):
            return None
        with self.session() as session:
            row = session.scalars(select(SchemaVersion).limit(1)).first()
            return row.version if row else None

    def table_names(self) -> list[str]:
        self.connect()
        return sorted(inspect(self.engine).get_table_names())

    def column_names(self, table: str) -> list[str]:
        self.connect()
        inspector = inspect(self.engine)
        if not inspector.has_table(table):
            return []
        return [column["name"] for column in inspector.get_columns(table)]

    # -- sessionök ----------------------------------------------------------
    @contextmanager
    def session(self) -> Iterator[Session]:
        """Tranzakciós session: sikeres blokk végén commit, hibánál rollback."""
        self.connect()
        assert self._session_factory is not None
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def __enter__(self) -> "Database":
        return self.connect()

    def __exit__(self, *exc_info: object) -> None:
        self.dispose()


def _enable_sqlite_pragmas(engine: Engine) -> None:
    """WAL napló és idegen kulcsok bekapcsolása minden kapcsolathoz.

    A WAL azért kell, hogy az írás (detektáló szálak) és az olvasás (webes
    végpontok) ne zárja ki egymást.
    """

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection, _record) -> None:  # pragma: no cover - driver hívja
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
        finally:
            cursor.close()
