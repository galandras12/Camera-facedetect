"""Szálbiztos, megosztott tároló a kamerák legfrissebb képkockáihoz.

Minden kamera olvasó szála ide írja a friss képkockát, és a webes réteg
innen olvassa. A tároló kameránként egyetlen képkockát tart (a legfrissebbet),
nem sort: egy megfigyelő rendszerben a régi képkocka értéktelen, egy növekvő
sor pedig csak memóriát enne és késleltetést okozna.

A hozzáférést egy ``threading.Lock`` védi. Mivel a ``Frame`` és a benne lévő
kép beolvasás után nem módosul, az olvasó biztonságosan dolgozhat vele a
záron kívül is - a következő képkocka új objektumként érkezik, nem írja
felül a korábbit.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # csak típusellenőrzéshez, hogy ne legyen körkörös import
    from capture.camera import Frame


class FrameStore:
    """Kameránkénti "legfrissebb képkocka" tároló."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._frames: "dict[str, Frame]" = {}
        self._events: dict[str, threading.Event] = {}

    def register(self, camera_name: str) -> None:
        """Felveszi a kamerát a tárolóba (kép nélkül)."""
        with self._lock:
            self._events.setdefault(camera_name, threading.Event())

    def publish(self, frame: "Frame") -> None:
        """Elmenti a kamera legfrissebb képkockáját, és jelez a várakozóknak."""
        with self._lock:
            self._frames[frame.camera_name] = frame
            event = self._events.setdefault(frame.camera_name, threading.Event())
        event.set()

    def get(self, camera_name: str) -> "Frame | None":
        """A kamera legutóbbi képkockája, vagy ``None``, ha még nincs."""
        with self._lock:
            return self._frames.get(camera_name)

    def snapshot(self) -> "dict[str, Frame]":
        """Az összes kamera legfrissebb képkockája egyetlen pillanatképben."""
        with self._lock:
            return dict(self._frames)

    def clear(self, camera_name: str) -> None:
        """Törli a kamera képkockáját (pl. a stream leállásakor)."""
        with self._lock:
            self._frames.pop(camera_name, None)

    def wait_for_frame(self, camera_name: str, timeout: float = 10.0) -> "Frame | None":
        """Vár a kamera következő friss képkockájára, majd visszaadja."""
        with self._lock:
            event = self._events.setdefault(camera_name, threading.Event())
        event.clear()
        if event.wait(timeout=timeout):
            return self.get(camera_name)
        return None

    def notify(self, camera_name: str) -> None:
        """Felébreszti a kamerára várakozókat kép nélkül (pl. leállításkor)."""
        with self._lock:
            event = self._events.setdefault(camera_name, threading.Event())
        event.set()

    @property
    def names(self) -> list[str]:
        with self._lock:
            return list(self._events)

    def __len__(self) -> int:
        with self._lock:
            return len(self._frames)
