"""Ismert arcok kezelése parancssorból.

    python register_face.py --name "Anna" kep1.jpg kep2.jpg   # felvétel
    python register_face.py --list                            # kik vannak felvéve
    python register_face.py --remove "Anna"                   # törlés
    python register_face.py --rebuild                         # cache újraépítése

A képek a ``faces/known/<Név>/`` mappába másolódnak. Ezek a referenciák: a
rendszer ezekből készít embeddinget. A futás közben mentett friss képek a
``faces/known/<Név>/seen/`` almappába kerülnek, és **nem** számítanak
referenciának - így egy rossz szögből készült pillanatkép nem rontja el a
felismerést.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

from core import ConfigError, load_config, setup_logging
from core.logging_setup import get_logger

logger = get_logger("register_face")

SAFE_NAME = re.compile(r"^[\w .\-áéíóöőúüűÁÉÍÓÖŐÚÜŰ]+$")
SEEN_SUBDIR = "seen"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="register_face.py",
        description="Ismert arcok felvétele, listázása és törlése",
        epilog='Példa: python register_face.py --name "Anna" anna1.jpg anna2.jpg',
    )
    parser.add_argument("images", nargs="*", help="a felvenni kívánt képek útvonala")
    parser.add_argument("--name", help="a személy neve (ez lesz a mappa neve is)")
    parser.add_argument("--list", action="store_true", help="a felvett személyek kiírása")
    parser.add_argument("--remove", metavar="NÉV", help="egy személy törlése a referenciák közül")
    parser.add_argument(
        "--rebuild", action="store_true", help="az embedding cache eldobása és újraépítése"
    )
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="ne ellenőrizze modellel, hogy van-e arc a képen (gyorsabb)",
    )
    parser.add_argument("--config", default="config.yaml", help="konfigurációs fájl útvonala")
    parser.add_argument("--env", default=".env", help=".env fájl útvonala")
    return parser.parse_args(argv)


def build_database(config, verify: bool):
    """Az ismert arcok adatbázisa (és opcionálisan a betöltött modell)."""
    from detection.face_db import KnownFaceDatabase
    from detection.face_embedder import InsightFaceEmbedder

    database = KnownFaceDatabase(
        known_dir=config.storage.known_faces_dir,
        cache_file=config.faces.cache_file,
        model_pack=config.faces.model_pack,
        match_threshold=config.faces.match_threshold,
    )
    embedder = InsightFaceEmbedder(config.faces).load() if verify else None
    return database, embedder


def command_list(config) -> int:
    """A felvett személyek és a referencia képeik kiírása."""
    database, _ = build_database(config, verify=False)
    references = database.reference_images()

    print(f"Ismert arcok mappája: {config.storage.known_faces_dir}")
    if not references:
        print("  (még senki nincs felvéve)")
        print('  Felvétel: python register_face.py --name "Anna" anna.jpg')
        return 0

    for name, images in references.items():
        seen_dir = config.storage.known_faces_dir / name / SEEN_SUBDIR
        seen = len(list(seen_dir.glob("*.jpg"))) if seen_dir.is_dir() else 0
        print(f"  - {name:<20} {len(images)} referencia kép | {seen} mentett pillanatkép")
    return 0


def command_remove(config, name: str) -> int:
    """Egy személy referencia mappájának törlése."""
    person_dir = config.storage.known_faces_dir / name
    if not person_dir.is_dir():
        logger.error("Nincs ilyen felvett személy: '%s'", name)
        return 1

    shutil.rmtree(person_dir)
    config.faces.cache_file.unlink(missing_ok=True)
    logger.info("Törölve: %s (a cache újraépül a következő indításnál)", person_dir)
    return 0


def command_rebuild(config, verify: bool) -> int:
    """Az embedding cache eldobása és újraépítése."""
    database, embedder = build_database(config, verify=True)
    database.invalidate_cache()
    database.load(embedder)
    logger.info(
        "Cache újraépítve: %d személy, %d arc (%s)",
        len(database.people), database.face_count, config.faces.cache_file,
    )
    return 0 if database.people else 1


def command_register(config, name: str, images: list[str], verify: bool) -> int:
    """Képek felvétele egy személy referenciái közé."""
    if not SAFE_NAME.match(name):
        logger.error(
            "A név csak betűt, számot, szóközt, pontot és kötőjelet tartalmazhat: '%s'", name
        )
        return 2
    if not images:
        logger.error("Adj meg legalább egy képet: python register_face.py --name \"%s\" kep.jpg", name)
        return 2

    sources: list[Path] = []
    for raw in images:
        path = Path(raw).expanduser()
        if not path.is_file():
            logger.error("A kép nem található: %s", path)
            return 1
        sources.append(path)

    database, embedder = build_database(config, verify)
    target_dir = config.storage.known_faces_dir / name
    target_dir.mkdir(parents=True, exist_ok=True)

    copied = 0
    for source in sources:
        if verify and not _has_single_face(embedder, source):
            continue
        target = _unique_target(target_dir, source)
        shutil.copy2(source, target)
        copied += 1
        logger.info("[%s] Referencia kép felvéve: %s", name, target.name)

    if not copied:
        logger.error(
            "Egyetlen kép sem került felvételre. Használható képen egy jól látható, "
            "szemből fotózott arc legyen."
        )
        return 1

    # A cache eldobása után a következő betöltés (vagy a --rebuild) újraépíti.
    database.invalidate_cache()
    if verify:
        database.load(embedder)
        logger.info(
            "Kész: %s felvéve %d referencia képpel. Ismert arcok: %s",
            name, len(database.people.get(name, [])), ", ".join(database.names),
        )
    else:
        logger.info("Kész: %s felvéve %d képpel (a cache a következő indításnál épül újra).", name, copied)
    return 0


def _has_single_face(embedder, path: Path) -> bool:
    """Ellenőrzi, hogy a képen pontosan egy arc van-e."""
    import cv2

    image = cv2.imread(str(path))
    if image is None:
        logger.error("A kép nem olvasható (támogatott formátum?): %s", path)
        return False

    faces = embedder.faces(image)
    if not faces:
        logger.error("Nem található arc a képen, kihagyom: %s", path.name)
        return False
    if len(faces) > 1:
        logger.warning(
            "Több arc (%d) van a képen: %s. A rendszer a legnagyobbat használja - "
            "jobb, ha csak a regisztrálandó személy van a képen.",
            len(faces), path.name,
        )
    return True


def _unique_target(target_dir: Path, source: Path) -> Path:
    """Ütközésmentes célfájl a referencia mappában."""
    target = target_dir / source.name
    index = 1
    while target.exists():
        target = target_dir / f"{source.stem}_{index}{source.suffix}"
        index += 1
    return target


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        config = load_config(args.config, args.env)
    except ConfigError as error:
        print(f"Konfigurációs hiba: {error}", file=sys.stderr)
        return 2

    setup_logging(level=config.log_level, log_file=config.log_file)
    config.storage.ensure_directories()

    try:
        if args.list:
            return command_list(config)
        if args.remove:
            return command_remove(config, args.remove)
        if args.rebuild:
            return command_rebuild(config, verify=True)
        if args.name:
            return command_register(config, args.name, args.images, verify=not args.no_verify)
    except Exception as error:  # a modell betöltése is elszállhat
        logger.error("%s", error)
        return 1

    print("Adj meg egy parancsot: --name NÉV kep.jpg | --list | --remove NÉV | --rebuild")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
