"""Belépési pont.

Betölti a konfigurációt, elindítja a naplózást, majd elindítja a webszervert,
ami a config.yaml összes engedélyezett kamerájának élő képét kiszolgálja.

    python main.py                    # webszerver indítása minden kamerával
    python main.py --check            # csak a konfiguráció ellenőrzése
    python main.py --check-cameras    # kamerakapcsolatok tesztelése, szerver nélkül
    python main.py --check-model      # a YOLO modell betöltésének ellenőrzése
    python main.py --check-faces      # az arcfelismerő modell és az ismert arcok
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
        description="Otthoni kamera-megfigyelő rendszer (6. fázis: eseménynapló adatbázissal)",
    )
    parser.add_argument("--config", default="config.yaml", help="konfigurációs fájl útvonala")
    parser.add_argument("--env", default=".env", help=".env fájl útvonala")
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="a config.yaml-ben megadott naplózási szint felülírása",
    )
    parser.add_argument("--host", help="a web.host felülírása (pl. 0.0.0.0)")
    parser.add_argument("--port", type=int, help="a web.port felülírása")
    parser.add_argument(
        "--check", action="store_true", help="csak a konfigurációt tölti be és összegzést ír ki"
    )
    parser.add_argument(
        "--check-model",
        action="store_true",
        help="betölti a YOLO modellt és kiírja a figyelt osztályokat, majd kilép",
    )
    parser.add_argument(
        "--check-faces",
        action="store_true",
        help="betölti az arcfelismerő modellt és az ismert arcokat, majd kilép",
    )
    parser.add_argument(
        "--check-cameras",
        "--check-camera",
        dest="check_cameras",
        action="store_true",
        help="megpróbál csatlakozni minden engedélyezett kamerához, és kiírja az eredményt",
    )
    return parser.parse_args(argv)


def log_startup_summary(config: AppConfig) -> None:
    """Kiírja a naplóba, mi került betöltésre."""
    logger.info("Alkalmazás: %s", config.name)
    logger.info("Konfiguráció: %s", config.config_path)
    logger.info("Rendszer inicializálva, %d kamera konfigurálva", len(config.cameras))
    logger.info("Ebből engedélyezve: %d", len(config.enabled_cameras()))

    for camera in config.cameras:
        state = "engedélyezve" if camera.enabled else "kikapcsolva"
        logger.info(
            "  - %-12s [%-12s] %s%s",
            camera.name,
            state,
            camera.safe_url(),
            f"  ({camera.description})" if camera.description else "",
        )

    logger.info(
        "Stream: %.0f FPS | %s | újracsatlakozás %.0f mp múlva | szélesség %s",
        config.capture.target_fps,
        config.capture.rtsp_transport.upper(),
        config.capture.reconnect_delay_seconds,
        config.capture.resize_width or "eredeti",
    )
    detection = config.detection
    if detection.enabled:
        logger.info(
            "Detektálás: %s (%s) | osztályok: %s | minden %d. képkocka | küszöbök: "
            "személy %.2f, állat %.2f, objektum %.2f",
            detection.model_path,
            detection.device,
            ", ".join(detection.classes),
            detection.frame_sample_rate,
            detection.person_confidence,
            detection.animal_confidence,
            detection.object_confidence,
        )
        overrides = detection.class_thresholds
        if overrides:
            logger.info(
                "Osztályonkénti küszöb felülírás: %s",
                ", ".join(f"{label} {value:.2f}" for label, value in sorted(overrides.items())),
            )
    else:
        logger.info("Detektálás: kikapcsolva (detection.enabled: false)")

    faces = config.faces
    if faces.enabled:
        logger.info(
            "Arcfelismerés: %s (%s) | egyezési küszöb %.2f | ismeretlen mentése: %s",
            faces.model_pack,
            faces.device,
            faces.match_threshold,
            "igen" if faces.save_unknown else "nem",
        )
        logger.info(
            "Arcok mappái: %s (ismert) | %s (ismeretlen)",
            config.storage.known_faces_dir, config.storage.unknown_faces_dir,
        )
    else:
        logger.info("Arcfelismerés: kikapcsolva (faces.enabled: false)")

    storage = config.storage
    if storage.save_events:
        from storage.database import sqlite_path

        logger.info(
            "Eseménynapló: %s | ritkítás: %.0f mp | esemény-képek: %s",
            sqlite_path(storage.database_url) or storage.database_url,
            storage.event_cooldown_seconds,
            "igen" if storage.save_event_images else "nem",
        )
    else:
        logger.info("Eseménynapló: kikapcsolva (storage.save_events: false)")

    if config.log_file:
        logger.info("Napló: %s", config.log_file)


def check_cameras(config: AppConfig) -> int:
    """Kapcsolódási teszt minden engedélyezett kamerához, párhuzamosan."""
    from capture import CameraManager

    cameras = config.enabled_cameras()
    if not cameras:
        logger.error("Nincs engedélyezett kamera a konfigurációban.")
        return 1

    manager = CameraManager(cameras, config.capture)
    timeout = config.capture.open_timeout_seconds + config.capture.read_timeout_seconds
    failures = 0

    with manager:
        for stream in manager.streams():
            logger.info("[%s] Kapcsolódási teszt: %s", stream.name, stream.camera.safe_url())
        for stream in manager.streams():
            frame = stream.read() or stream.wait_for_frame(timeout=timeout)
            if frame is None:
                failures += 1
                logger.error(
                    "[%s] SIKERTELEN - nem érkezett képkocka. Utolsó hiba: %s",
                    stream.name, stream.stats.last_error or "ismeretlen",
                )
                continue
            width, height = frame.size
            logger.info(
                "[%s] SIKERES - %dx%d méretű képkocka érkezett.", stream.name, width, height
            )

    logger.info("Kamera teszt: %d/%d sikeres.", len(cameras) - failures, len(cameras))
    return 1 if failures else 0


def check_model(config: AppConfig) -> int:
    """Betölti a YOLO modellt, és kiírja, mely osztályokat figyeli."""
    from detection import ObjectDetector
    from detection.object_detector import DetectorError, category_for

    if not config.detection.enabled:
        logger.warning("A detektálás ki van kapcsolva (detection.enabled: false).")
        return 0

    logger.info("Modell betöltése: %s (%s)", config.detection.model_path, config.detection.device)
    try:
        ObjectDetector(config.detection).load()
    except DetectorError as error:
        logger.error("SIKERTELEN - %s", error)
        return 1

    for label in config.detection.classes:
        category = category_for(label)
        logger.info(
            "  %-10s kategória: %-7s küszöb: %.2f",
            label, category, config.detection.confidence_for(label, category),
        )
    logger.info("SIKERES - a modell betöltődött és a figyelt osztályok feloldva.")
    return 0


def check_faces(config: AppConfig) -> int:
    """Betölti az arcfelismerő modellt és az ismert arcok adatbázisát."""
    from detection.face_embedder import FaceModelError
    from detection.face_recognizer import FaceRecognizer

    if not config.faces.enabled:
        logger.warning("Az arcfelismerés ki van kapcsolva (faces.enabled: false).")
        return 0

    logger.info("Arcfelismerő modell betöltése: %s", config.faces.model_pack)
    recognizer = FaceRecognizer(config.faces, config.storage)
    try:
        recognizer.load()
    except FaceModelError as error:
        logger.error("SIKERTELEN - %s", error)
        return 1

    names = recognizer.known_names
    if not names:
        logger.warning(
            "A modell betöltődött, de még senki nincs regisztrálva. "
            'Felvétel: python register_face.py --name "Anna" anna.jpg'
        )
        return 0

    for name in names:
        count = len(recognizer.database.people.get(name, []))
        logger.info("  %-20s %d referencia arc", name, count)
    logger.info("SIKERES - %d ismert személy, %d arc betöltve.", len(names), recognizer.database.face_count)
    return 0


def serve(config: AppConfig, host: str | None, port: int | None) -> int:
    """Elindítja a webszervert az élő képpel."""
    import uvicorn

    from web import create_app

    cameras = config.enabled_cameras()
    bind_host = host or config.web.host
    bind_port = port or config.web.port
    display_host = "localhost" if bind_host in ("0.0.0.0", "127.0.0.1") else bind_host

    logger.info("Kamerák a webes felületen (%d): %s", len(cameras), ", ".join(c.name for c in cameras))
    logger.info("Nyisd meg a böngészőben: http://%s:%d/", display_host, bind_port)
    for camera in cameras:
        logger.info(
            "  MJPEG stream - %s: http://%s:%d/stream/%s",
            camera.name, display_host, bind_port, camera.name,
        )
    if config.detection.enabled:
        logger.info(
            "Felismerés: kameránként külön szálon, %s modellel", config.detection.model_path
        )
    if config.faces.enabled:
        logger.info(
            "Arcfelismerés: %s modellel, a person találatok kivágásain", config.faces.model_pack
        )
    if config.storage.save_events:
        logger.info(
            "Eseménynapló: http://%s:%d/api/events", display_host, bind_port
        )
    logger.info("Leállítás: Ctrl+C (minden kamera- és detektáló szál rendezetten leáll)")

    # log_config=None: a saját naplózási beállításunkat használja az uvicorn is.
    uvicorn.run(create_app(config), host=bind_host, port=bind_port, log_config=None)
    return 0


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

    try:
        if args.check:
            return 0
        if args.check_model:
            return check_model(config)
        if args.check_faces:
            return check_faces(config)
        if args.check_cameras:
            return check_cameras(config)
        return serve(config, args.host, args.port)
    except ConfigError as error:
        logger.error("Konfigurációs hiba: %s", error)
        return 2
    except KeyboardInterrupt:
        logger.info("Leállítva.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
