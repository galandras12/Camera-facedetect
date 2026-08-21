"""Belépési pont - 1. fázis: konfiguráció + kamerastream kezelés.

Használat:
    python main.py list                  # konfigurált kamerák listája
    python main.py test --camera bejarat # egy képkocka lekérése és mentése
    python main.py run --duration 30     # összes kamera streamelése + állapot
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time
from datetime import datetime
from pathlib import Path
from types import FrameType

import cv2

from capture import CameraManager, grab_single_frame
from core import AppConfig, ConfigError, load_config, setup_logging

logger = logging.getLogger("main")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Otthoni kamera-megfigyelő rendszer (1. fázis: stream kezelés)",
    )
    parser.add_argument("--config", default="config.yaml", help="konfigurációs fájl útvonala")
    parser.add_argument("--env", default=".env", help=".env fájl útvonala")

    sub = parser.add_subparsers(dest="command")
    sub.add_parser("list", help="a konfigurált kamerák kiírása")

    test_parser = sub.add_parser("test", help="egy képkocka lekérése kameránként")
    test_parser.add_argument("--camera", help="csak ez az egy kamera (alapból mind)")
    test_parser.add_argument(
        "--no-save", action="store_true", help="ne mentsen képet, csak jelezzen vissza"
    )

    run_parser = sub.add_parser("run", help="folyamatos streamelés (Ctrl+C a leállításhoz)")
    run_parser.add_argument(
        "--duration", type=float, default=0.0, help="futásidő másodpercben (0 = végtelen)"
    )
    return parser.parse_args(argv)


def _load(args: argparse.Namespace) -> AppConfig:
    config = load_config(args.config, args.env)
    setup_logging(config.log_level, config.log_file)
    config.paths.ensure()
    logger.debug("Konfiguráció betöltve: %s", config.config_path)
    return config


def command_list(config: AppConfig) -> int:
    print(f"Konfiguráció: {config.config_path}")
    print(f"Kamerák ({len(config.cameras)} db, ebből engedélyezve: {len(config.enabled_cameras())}):")
    for camera in config.cameras:
        state = "engedélyezve" if camera.enabled else "kikapcsolva"
        fps = camera.target_fps or config.capture.target_fps
        print(f"  - {camera.name:<12} [{state:<12}] {camera.safe_source()}  ({fps:g} FPS cél)")
    return 0


def command_test(config: AppConfig, camera_name: str | None, save: bool) -> int:
    cameras = [config.get_camera(camera_name)] if camera_name else config.enabled_cameras()
    if not cameras:
        logger.error("Nincs engedélyezett kamera, amit tesztelni lehetne.")
        return 1

    failures = 0
    for camera in cameras:
        logger.info("[%s] Teszt kapcsolat: %s", camera.name, camera.safe_source())
        started = time.time()
        frame = grab_single_frame(camera, config.capture)
        if frame is None:
            failures += 1
            logger.error("[%s] SIKERTELEN - nem érkezett képkocka.", camera.name)
            continue

        width, height = frame.size
        elapsed = time.time() - started
        logger.info(
            "[%s] OK - %dx%d képkocka %.2f mp alatt.", camera.name, width, height, elapsed
        )
        if save:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            target = Path(config.paths.snapshots_dir) / f"{camera.name}-{stamp}.jpg"
            if cv2.imwrite(str(target), frame.image):
                logger.info("[%s] Kép mentve: %s", camera.name, target)
            else:
                failures += 1
                logger.error("[%s] A kép mentése sikertelen: %s", camera.name, target)

    return 1 if failures else 0


def command_run(config: AppConfig, duration: float) -> int:
    manager = CameraManager.from_config(config)
    if not len(manager):
        logger.error("Nincs engedélyezett kamera. Állíts be egyet a %s fájlban.", config.config_path)
        return 1

    stop = False

    def handle_signal(signum: int, _frame: FrameType | None) -> None:
        nonlocal stop
        logger.info("Leállítási jelzés (%s), streamek zárása...", signal.Signals(signum).name)
        stop = True

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    deadline = time.time() + duration if duration > 0 else None
    interval = config.capture.stats_interval_seconds

    with manager:
        logger.info("Streamelés indul %d kamerával. Ctrl+C a leállításhoz.", len(manager))
        next_report = time.time() + interval
        while not stop:
            time.sleep(0.2)
            now = time.time()
            if deadline is not None and now >= deadline:
                logger.info("Beállított futásidő letelt (%.0f mp).", duration)
                break
            if now >= next_report:
                next_report = now + interval
                for line in manager.status_lines():
                    logger.info("Állapot | %s", line)

    logger.info("Leállt.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        config = _load(args)
    except ConfigError as error:
        print(f"Konfigurációs hiba: {error}", file=sys.stderr)
        return 2

    try:
        if args.command == "list":
            return command_list(config)
        if args.command == "test":
            return command_test(config, args.camera, save=not args.no_save)
        return command_run(config, getattr(args, "duration", 0.0))
    except ConfigError as error:
        logger.error("Konfigurációs hiba: %s", error)
        return 2
    except KeyboardInterrupt:
        logger.info("Megszakítva.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
