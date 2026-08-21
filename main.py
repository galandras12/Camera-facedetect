"""Belépési pont.

Betölti a konfigurációt, elindítja a naplózást, majd elindítja a webszervert,
ami a config.yaml első kamerájának élő képét szolgálja ki.

    python main.py                    # webszerver indítása
    python main.py --check            # csak a konfiguráció ellenőrzése
    python main.py --check-camera     # kamerakapcsolat tesztelése, szerver nélkül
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
        description="Otthoni kamera-megfigyelő rendszer (2. fázis: egy kamera élő képe weben)",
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
        "--check-camera",
        action="store_true",
        help="megpróbál csatlakozni az első kamerához, és kiírja az eredményt",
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
    if config.log_file:
        logger.info("Napló: %s", config.log_file)


def check_camera(config: AppConfig) -> int:
    """Egyszeri kapcsolódási teszt az első kamerához."""
    from capture import CameraStream

    camera = config.primary_camera()
    logger.info("[%s] Kapcsolódási teszt: %s", camera.name, camera.safe_url())

    stream = CameraStream(camera, config.capture).start()
    try:
        timeout = config.capture.open_timeout_seconds + config.capture.read_timeout_seconds
        frame = stream.wait_for_frame(timeout=timeout)
        if frame is None:
            logger.error(
                "[%s] SIKERTELEN - %.0f mp alatt nem érkezett képkocka. Utolsó hiba: %s",
                camera.name, timeout, stream.stats.last_error or "ismeretlen",
            )
            return 1
        width, height = frame.size
        logger.info("[%s] SIKERES - %dx%d méretű képkocka érkezett.", camera.name, width, height)
        return 0
    finally:
        stream.stop()


def serve(config: AppConfig, host: str | None, port: int | None) -> int:
    """Elindítja a webszervert az élő képpel."""
    import uvicorn

    from web import create_app

    camera = config.primary_camera()
    bind_host = host or config.web.host
    bind_port = port or config.web.port
    display_host = "localhost" if bind_host in ("0.0.0.0", "127.0.0.1") else bind_host

    logger.info("Kamera a webes felületen: '%s'", camera.name)
    logger.info("Nyisd meg a böngészőben: http://%s:%d/", display_host, bind_port)
    logger.info("Közvetlen MJPEG stream: http://%s:%d/stream/%s", display_host, bind_port, camera.name)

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
        if args.check_camera:
            return check_camera(config)
        return serve(config, args.host, args.port)
    except ConfigError as error:
        logger.error("Konfigurációs hiba: %s", error)
        return 2
    except KeyboardInterrupt:
        logger.info("Leállítva.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
