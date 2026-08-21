"""Több kamera streamjének egyidejű kezelése."""

from __future__ import annotations

import logging

from capture.camera import CameraStream, Frame, StreamStats
from core.config import AppConfig, CameraConfig, CaptureConfig

logger = logging.getLogger(__name__)


class CameraManager:
    """Kameránként egy-egy ``CameraStream`` életciklusát fogja össze."""

    def __init__(self, cameras: list[CameraConfig], capture_config: CaptureConfig) -> None:
        self.capture_config = capture_config
        self._streams: dict[str, CameraStream] = {
            camera.name: CameraStream(camera, capture_config) for camera in cameras
        }

    @classmethod
    def from_config(cls, config: AppConfig) -> "CameraManager":
        """Csak az engedélyezett kamerákkal hozza létre a menedzsert."""
        return cls(config.enabled_cameras(), config.capture)

    # -- életciklus ---------------------------------------------------------
    def start_all(self) -> "CameraManager":
        if not self._streams:
            logger.warning("Nincs engedélyezett kamera a konfigurációban.")
        for stream in self._streams.values():
            stream.start()
        return self

    def stop_all(self) -> None:
        for stream in self._streams.values():
            stream.stop()

    def __enter__(self) -> "CameraManager":
        return self.start_all()

    def __exit__(self, *exc_info: object) -> None:
        self.stop_all()

    # -- lekérdezés ---------------------------------------------------------
    @property
    def names(self) -> list[str]:
        return list(self._streams)

    def __len__(self) -> int:
        return len(self._streams)

    def get(self, name: str) -> CameraStream:
        try:
            return self._streams[name]
        except KeyError:
            known = ", ".join(self._streams) or "(nincs)"
            raise KeyError(f"Ismeretlen kamera: '{name}'. Elérhető: {known}") from None

    def streams(self) -> list[CameraStream]:
        return list(self._streams.values())

    def latest_frames(self) -> dict[str, Frame]:
        """A kamerák legfrissebb képkockái (csak ahol már van kép)."""
        frames: dict[str, Frame] = {}
        for name, stream in self._streams.items():
            frame = stream.read()
            if frame is not None:
                frames[name] = frame
        return frames

    def stats(self) -> dict[str, StreamStats]:
        return {name: stream.stats for name, stream in self._streams.items()}

    def status_lines(self) -> list[str]:
        """Ember által olvasható állapotsorok naplózáshoz."""
        lines: list[str] = []
        for name, stats in self.stats().items():
            if stats.connected:
                lines.append(
                    f"{name}: OK | {stats.fps:.1f} FPS | {stats.frames_received} képkocka "
                    f"| újracsatlakozás: {stats.reconnects}"
                )
            else:
                lines.append(
                    f"{name}: OFFLINE | {stats.last_error or 'nincs kapcsolat'} "
                    f"| újracsatlakozás: {stats.reconnects}"
                )
        return lines
