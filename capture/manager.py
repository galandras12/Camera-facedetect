"""Több kamera streamjének egyidejű kezelése (interfész vázlat).

Megvalósítás: későbbi fázis. A 2. fázis még csak a config.yaml első
kameráját streameli, egyetlen ``CameraStream`` példánnyal.
"""

from __future__ import annotations

from capture.camera import CameraStream, Frame
from core.config import AppConfig, CameraConfig


class CameraManager:
    """Kameránként egy-egy ``CameraStream`` életciklusát fogja össze."""

    def __init__(self, cameras: list[CameraConfig]) -> None:
        self.cameras = cameras

    @classmethod
    def from_config(cls, config: AppConfig) -> "CameraManager":
        """Csak az engedélyezett kamerákkal hozza létre a menedzsert."""
        return cls(config.enabled_cameras())

    @property
    def names(self) -> list[str]:
        return [camera.name for camera in self.cameras]

    def start_all(self) -> "CameraManager":
        """Elindítja az összes kamera streamjét."""
        raise NotImplementedError("A több kamerás kezelés egy későbbi fázisban készül el.")

    def stop_all(self) -> None:
        """Leállítja az összes kamera streamjét."""
        raise NotImplementedError("A több kamerás kezelés egy későbbi fázisban készül el.")

    def get(self, name: str) -> CameraStream:
        """Egy adott kamera streamje név alapján."""
        raise NotImplementedError("A több kamerás kezelés egy későbbi fázisban készül el.")

    def latest_frames(self) -> dict[str, Frame]:
        """A kamerák legfrissebb képkockái kameranév szerint."""
        raise NotImplementedError("A több kamerás kezelés egy későbbi fázisban készül el.")
