"""Adatbázis létrehozása, ellenőrzése és egyszerű migrálása.

    python init_db.py                 # létrehozza a hiányzó táblákat
    python init_db.py --info          # kiírja a séma állapotát
    python init_db.py --migrate       # hiányzó oszlopok pótlása
    python init_db.py --reset --yes   # minden adat törlése és újraépítés

A rendszer indulásakor a séma amúgy is létrejön, ha még nincs. Ez a script
akkor hasznos, ha a séma változik: a ``--migrate`` az új, még hiányzó
oszlopokat adja hozzá a meglévő táblákhoz, adatvesztés nélkül.

Korlát: az SQLite ``ALTER TABLE`` csak oszlop hozzáadását támogatja. Oszlop
törléséhez vagy típusváltáshoz a ``--reset`` (és az adatok elvesztése), vagy
kézi átalakítás kell - ilyenkor a script megmondja, mi az eltérés.
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from core import ConfigError, load_config, setup_logging
from core.logging_setup import get_logger
from storage.database import Database, DatabaseError
from storage.models import SCHEMA_VERSION, Base

logger = get_logger("init_db")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="init_db.py",
        description="Az eseménynapló adatbázisának létrehozása és migrálása",
    )
    parser.add_argument("--config", default="config.yaml", help="konfigurációs fájl útvonala")
    parser.add_argument("--env", default=".env", help=".env fájl útvonala")
    parser.add_argument("--info", action="store_true", help="a séma állapotának kiírása")
    parser.add_argument("--migrate", action="store_true", help="hiányzó oszlopok pótlása")
    parser.add_argument("--reset", action="store_true", help="MINDEN adat törlése és újraépítés")
    parser.add_argument("--yes", action="store_true", help="a --reset megerősítése kérdés nélkül")
    return parser.parse_args(argv)


def expected_schema() -> dict[str, dict[str, str]]:
    """A kód szerinti táblák és oszlopaik (név -> SQL típus)."""
    return {
        name: {column.name: column.type.compile() for column in table.columns}
        for name, table in Base.metadata.tables.items()
    }


def describe(database: Database) -> dict:
    """A kód és az adatbázis sémájának összevetése."""
    expected = expected_schema()
    tables = set(database.table_names())

    missing_tables = sorted(set(expected) - tables)
    missing_columns: dict[str, list[str]] = {}
    extra_columns: dict[str, list[str]] = {}

    for table, columns in expected.items():
        if table not in tables:
            continue
        actual = set(database.column_names(table))
        missing = sorted(set(columns) - actual)
        extra = sorted(actual - set(columns))
        if missing:
            missing_columns[table] = missing
        if extra:
            extra_columns[table] = extra

    return {
        "tables": sorted(tables),
        "missing_tables": missing_tables,
        "missing_columns": missing_columns,
        "extra_columns": extra_columns,
        "db_version": database.schema_version(),
        "code_version": SCHEMA_VERSION,
    }


def command_info(database: Database) -> int:
    """A séma állapotának kiírása."""
    state = describe(database)
    print(f"Adatbázis: {database.file_path or database.database_url}")
    print(f"Séma verzió: adatbázis={state['db_version']} | kód={state['code_version']}")
    print(f"Táblák: {', '.join(state['tables']) or '(nincs)'}")

    if state["missing_tables"]:
        print(f"Hiányzó táblák: {', '.join(state['missing_tables'])}")
    for table, columns in state["missing_columns"].items():
        print(f"Hiányzó oszlopok - {table}: {', '.join(columns)}")
    for table, columns in state["extra_columns"].items():
        print(f"Fölösleges oszlopok (a kódban már nincsenek) - {table}: {', '.join(columns)}")

    if not state["missing_tables"] and not state["missing_columns"]:
        print("A séma naprakész.")
    else:
        print("Futtasd a migrálást: python init_db.py --migrate")
    return 0


def command_create(database: Database) -> int:
    """A hiányzó táblák létrehozása."""
    before = set(database.table_names())
    database.create_schema()
    created = sorted(set(database.table_names()) - before)

    if created:
        logger.info("Létrehozott táblák: %s", ", ".join(created))
    else:
        logger.info("Minden tábla megvan (séma verzió: %d).", SCHEMA_VERSION)
    logger.info("Adatbázis: %s", database.file_path or database.database_url)
    return 0


def command_migrate(database: Database) -> int:
    """Hiányzó táblák létrehozása és hiányzó oszlopok pótlása."""
    database.create_schema()  # az új táblák így már meg is vannak
    state = describe(database)

    if not state["missing_columns"]:
        logger.info("Nincs pótolandó oszlop, a séma naprakész (verzió: %d).", SCHEMA_VERSION)
        if state["extra_columns"]:
            logger.warning(
                "A kódban már nem szereplő oszlopok maradtak: %s. Az SQLite nem tud "
                "oszlopot törölni; ha zavaró, mentsd el az adatokat és futtass --reset-et.",
                state["extra_columns"],
            )
        return 0

    expected = expected_schema()
    added = 0
    with database.engine.begin() as connection:
        for table, columns in state["missing_columns"].items():
            for column in columns:
                sql = f'ALTER TABLE {table} ADD COLUMN {column} {expected[table][column]}'
                try:
                    connection.execute(text(sql))
                except SQLAlchemyError as error:
                    logger.error("Az oszlop hozzáadása sikertelen (%s.%s): %s", table, column, error)
                    return 1
                added += 1
                logger.info("Oszlop hozzáadva: %s.%s (%s)", table, column, expected[table][column])

    logger.info("Migrálás kész: %d oszlop hozzáadva.", added)
    return 0


def command_reset(database: Database, confirmed: bool) -> int:
    """Az összes tábla eldobása és újraépítése (minden adat elvész)."""
    if not confirmed:
        print(
            "A --reset MINDEN eseményt töröl az adatbázisból. "
            "Ha biztos vagy benne, futtasd így: python init_db.py --reset --yes",
            file=sys.stderr,
        )
        return 2

    database.connect()
    Base.metadata.drop_all(database.engine)
    database.create_schema()
    logger.warning("Az adatbázis újraépült, minden korábbi esemény törlődött.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        config = load_config(args.config, args.env)
    except ConfigError as error:
        print(f"Konfigurációs hiba: {error}", file=sys.stderr)
        return 2

    setup_logging(level=config.log_level, log_file=config.log_file)
    config.storage.ensure_directories()

    database = Database(config.storage)
    try:
        database.connect()
        if args.info:
            return command_info(database)
        if args.reset:
            return command_reset(database, args.yes)
        if args.migrate:
            return command_migrate(database)
        return command_create(database)
    except DatabaseError as error:
        logger.error("%s", error)
        return 1
    finally:
        database.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
