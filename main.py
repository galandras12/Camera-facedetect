"""Belépési pont - 1. fázis: alapváz.

Betölti a konfigurációt, elindítja a naplózást, létrehozza a mentési
mappákat, és kiírja az indulási összegzést. Kamerakapcsolódás, detektálás
és webszerver még nincs - azok a következő fázisokban jönnek.

    python main.py
    python main.py --config config.yaml --log-level DEBUG
"""

from __future__ import annotations

import argparse
import sys

from core import AppConfig, ConfigError, load_config, setup_logging
from core.logging_setup import get_logger

logger = get_logger("main")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Otthoni kamera-megfigyelő rendszer (1. fázis: alapváz)",
    )
    parser.add_argument("--config", default="config.yaml", help="konfigurációs fájl útvonala")
    parser.add_argument("--env", default=".env", help=".env fájl útvonala")
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="a config.yaml-ben megadott naplózási szint felülírása",
    )
    return parser.parse_args(argv)


def log_startup_summary(config: AppConfig) -> None:
    """Kiírja a naplóba, mi került betöltésre."""
    logger.info("Alkalmazás: %s", config.name)
    logger.info("Konfiguráció: %s", config.config_path)

    enabled = config.enabled_cameras()
    logger.info("Rendszer inicializálva, %d kamera konfigurálva", len(config.cameras))
    logger.info("Ebből engedélyezve: %d", len(enabled))

    for camera in config.cameras:
        state = "engedélyezve" if camera.enabled else "kikapcsolva"
        logger.info(
            "  - %-12s [%-12s] %s%s",
            camera.name,
            state,
            camera.safe_url(),
            f"  ({camera.description})" if camera.description else "",
        )
        if camera.enabled and not camera.username:
            logger.warning(
                "  - %s: nincs megadva felhasználónév/jelszó. Töltsd ki a .env fájlt "
                "(minta: .env.example), különben a kamera nem lesz elérhető.",
                camera.name,
            )

    detection = config.detection
    logger.info(
        "Detektálás: minden %d. képkocka | küszöbök - objektum %.2f, személy %.2f, "
        "állat %.2f, arc %.2f",
        detection.frame_sample_rate,
        detection.object_confidence,
        detection.person_confidence,
        detection.animal_confidence,
        detection.face_confidence,
    )
    logger.info("Adatbázis: %s", config.storage.database_url)
    logger.info("Esemény-képek: %s", config.storage.events_dir)
    logger.info(
        "Arcok: %s (ismert) | %s (ismeretlen)",
        config.storage.known_faces_dir,
        config.storage.unknown_faces_dir,
    )
    if config.log_file:
        logger.info("Napló: %s", config.log_file)
    logger.info("Következő fázis: kamerastream olvasás és objektumfelismerés.")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        config = load_config(args.config, args.env)
    except ConfigError as error:
        # A naplózás még nincs beállítva, ezért közvetlenül a hibakimenetre írunk.
        print(f"Konfigurációs hiba: {error}", file=sys.stderr)
        return 2

    setup_logging(
        level=args.log_level or config.log_level,
        log_file=config.log_file,
        max_bytes=config.log_max_bytes,
        backup_count=config.log_backup_count,
    )

    try:
        config.storage.ensure_directories()
    except OSError as error:
        print(f"Nem sikerült létrehozni a mentési mappákat: {error}", file=sys.stderr)
        return 3

    log_startup_summary(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
