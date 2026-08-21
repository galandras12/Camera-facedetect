"""Egy kamera RTSP streamjének olvasása OpenCV-vel.

A háttérszál folyamatosan üríti a dekóder pufferét (``grab``), és csak a
kívánt FPS ütemében dekódolja ki a képkockát (``retrieve``). Így a fogyasztó
(a webes MJPEG stream) mindig a legfrissebb képet kapja, nem pedig egy
felgyűlt sor elejét.

Kapcsolódási hiba esetén a szál nem áll le: a konfigurált várakozás után
(``capture.reconnect_delay_seconds``, alapértelmezés 5 mp) újrapróbálkozik.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, replace
from typing import Any

import cv2

from capture.frame_store import FrameStore
from core.config import CameraConfig, CaptureConfig

logger = logging.getLogger(__name__)

_NETWORK_SCHEMES = ("rtsp://", "rtsps://", "rtmp://", "http://", "https://")


@dataclass(frozen=True)
class Frame:
    """Egy dekódolt képkocka a hozzá tartozó metaadatokkal."""

    camera_name: str
    image: Any
    timestamp: float
    index: int

    @property
    def age_seconds(self) -> float:
        return time.time() - self.timestamp

    @property
    def size(self) -> tuple[int, int]:
        height, width = self.image.shape[:2]
        return width, height


@dataclass(frozen=True)
class StreamStats:
    """A stream pillanatnyi állapota."""

    connected: bool = False
    frames_received: int = 0
    reconnects: int = 0
    fps: float = 0.0
    last_frame_at: float | None = None
    last_error: str | None = None


class CameraStream:
    """Egy kamera streamjét olvasó, automatikusan újracsatlakozó egység.

    Használat::

        stream = CameraStream(camera_config, capture_config).start()
        frame = stream.wait_for_frame(timeout=10)
        ...
        stream.stop()
    """

    def __init__(
        self,
        camera: CameraConfig,
        capture: CaptureConfig,
        store: FrameStore | None = None,
    ) -> None:
        """:param store: közös képkocka tároló; ha nincs megadva, sajátot kap."""
        self.camera = camera
        self.capture_config = capture
        self.store = store if store is not None else FrameStore()
        self.store.register(camera.name)
        self._interval = 1.0 / capture.target_fps if capture.target_fps > 0 else 0.0

        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._stats = StreamStats()

    # -- életciklus ---------------------------------------------------------
    @property
    def name(self) -> str:
        return self.camera.name

    def start(self) -> "CameraStream":
        """Elindítja a háttérszálat, ami a streamet olvassa."""
        if self._thread and self._thread.is_alive():
            return self
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name=f"camera-{self.camera.name}", daemon=True
        )
        self._thread.start()
        logger.info("[%s] Stream szál elindítva: %s", self.camera.name, self.camera.safe_url())
        return self

    def request_stop(self) -> None:
        """Jelez a szálnak, hogy álljon le - de nem vár rá.

        Több kamera leállításakor előbb mindegyiknek jelzünk, és csak utána
        várjuk meg őket, hogy a leállás ne kameránként sorban történjen.
        """
        self._stop_event.set()
        self.store.notify(self.camera.name)

    def stop(self, timeout: float = 5.0) -> None:
        """Leállítja a háttérszálat és megvárja a befejeződését."""
        self.request_stop()
        thread = self._thread
        self._thread = None
        if thread and thread.is_alive():
            thread.join(timeout=timeout)
            if thread.is_alive():
                # Egy elérhetetlen kameránál a szál az OpenCV kapcsolatnyitásában
                # várakozik, ami nem szakítható meg. Démon szálról van szó, így
                # nem tartja életben a folyamatot: a kilépéskor megszűnik.
                logger.warning(
                    "[%s] A stream szál még a kapcsolatnyitásban vár (%.0f mp). "
                    "Démon szál, a folyamattal együtt megszűnik.",
                    self.camera.name, timeout,
                )
                return
        logger.info("[%s] Stream szál leállítva", self.camera.name)

    def __enter__(self) -> "CameraStream":
        return self.start()

    def __exit__(self, *exc_info: object) -> None:
        self.stop()

    # -- lekérdezés ---------------------------------------------------------
    @property
    def stats(self) -> StreamStats:
        with self._lock:
            return self._stats

    @property
    def is_connected(self) -> bool:
        with self._lock:
            return self._stats.connected

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def read(self) -> Frame | None:
        """A legutóbbi képkocka (blokkolás nélkül); ``None``, ha még nincs."""
        return self.store.get(self.camera.name)

    def wait_for_frame(self, timeout: float = 10.0) -> Frame | None:
        """Vár a következő friss képkockára, majd visszaadja."""
        return self.store.wait_for_frame(self.camera.name, timeout=timeout)

    # -- belső: kapcsolat ---------------------------------------------------
    def _apply_ffmpeg_options(self) -> None:
        """FFmpeg opciók (RTSP transport, timeout) az OpenCV számára.

        Az OpenCV ezt a környezeti változót a ``VideoCapture`` megnyitásakor
        olvassa, ezért közvetlenül a megnyitás előtt állítjuk be.
        """
        timeout_us = int(self.capture_config.open_timeout_seconds * 1_000_000)
        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
            f"rtsp_transport;{self.capture_config.rtsp_transport}"
            f"|stimeout;{timeout_us}"
            f"|timeout;{timeout_us}"
        )

    def _open(self) -> cv2.VideoCapture:
        """Megnyitja a streamet (RTSP URL vagy helyi videófájl)."""
        self._apply_ffmpeg_options()
        source = self.camera.build_url()
        capture = cv2.VideoCapture(source, cv2.CAP_FFMPEG)
        if capture.isOpened():
            capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # csak a legfrissebb kép kell
        return capture

    def _connection_hint(self) -> str:
        """Segítő szöveg sikertelen kapcsolódáshoz."""
        return (
            "Ellenőrizd: elérhető-e a kamera IP-címe a hálózaton, jó-e a "
            "felhasználónév/jelszó (.env), és be van-e kapcsolva az RTSP "
            "(TAPO: Beállítások -> Speciális beállítások -> Kamera fiók)."
        )

    def _is_network_source(self) -> bool:
        return self.camera.build_url().startswith(_NETWORK_SCHEMES)

    def _file_frame_interval(self, capture: cv2.VideoCapture) -> float:
        """Videófájl forrásnál a natív FPS-hez igazított képkocka-időköz.

        Élő RTSP streamnél a ``grab`` a hálózat ütemében blokkol, ezért ott
        nincs szükség késleltetésre. Egy videófájl viszont maximális
        sebességgel olvasódna ki, ezért azt valós idejűre lassítjuk.
        """
        if self._is_network_source():
            return 0.0
        native_fps = capture.get(cv2.CAP_PROP_FPS) or 0.0
        if native_fps <= 0 or native_fps > 240:
            return 0.0
        return 1.0 / native_fps

    # -- belső: állapot -----------------------------------------------------
    def _publish(self, image: Any) -> None:
        now = time.time()
        with self._lock:
            previous = self._stats.last_frame_at
            fps = self._stats.fps
            if previous is not None and now > previous:
                instant = 1.0 / (now - previous)
                # exponenciális mozgóátlag, hogy ne ugráljon a kijelzett FPS
                fps = instant if fps == 0.0 else 0.8 * fps + 0.2 * instant
            self._stats = replace(
                self._stats,
                connected=True,
                frames_received=self._stats.frames_received + 1,
                fps=fps,
                last_frame_at=now,
                last_error=None,
            )
            frame = Frame(
                camera_name=self.camera.name,
                image=image,
                timestamp=now,
                index=self._stats.frames_received,
            )
        self.store.publish(frame)

    def _mark_disconnected(self, error: str, *, count_reconnect: bool = False) -> None:
        with self._lock:
            self._stats = replace(
                self._stats,
                connected=False,
                fps=0.0,
                last_error=error,
                reconnects=self._stats.reconnects + (1 if count_reconnect else 0),
            )

    @staticmethod
    def _resize(image: Any, target_width: int | None) -> Any:
        if not target_width:
            return image
        height, width = image.shape[:2]
        if width == target_width:
            return image
        scale = target_width / float(width)
        return cv2.resize(image, (target_width, max(1, int(round(height * scale)))))

    # -- belső: futás -------------------------------------------------------
    def _run(self) -> None:
        delay = self.capture_config.reconnect_delay_seconds
        while not self._stop_event.is_set():
            capture = self._open()
            if not capture.isOpened():
                capture.release()
                self._mark_disconnected("A stream megnyitása sikertelen", count_reconnect=True)
                logger.error(
                    "[%s] Nem sikerült csatlakozni ehhez: %s. %s Újrapróbálkozás %.0f mp múlva.",
                    self.camera.name, self.camera.safe_url(), self._connection_hint(), delay,
                )
                if self._stop_event.wait(delay):
                    break
                continue

            logger.info("[%s] Csatlakozva: %s", self.camera.name, self.camera.safe_url())
            self._read_loop(capture)
            capture.release()

            if self._stop_event.is_set():
                break
            logger.info("[%s] Újracsatlakozás %.0f mp múlva...", self.camera.name, delay)
            if self._stop_event.wait(delay):
                break

        self._mark_disconnected("A stream le van állítva")

    def _read_loop(self, capture: cv2.VideoCapture) -> None:
        """Olvas, amíg a stream él; megszakadás esetén visszatér."""
        file_interval = self._file_frame_interval(capture)
        next_grab = time.time()
        last_decoded = 0.0
        last_success = time.time()

        while not self._stop_event.is_set():
            if file_interval:
                sleep_for = next_grab - time.time()
                if sleep_for > 0 and self._stop_event.wait(sleep_for):
                    return
                next_grab = max(time.time(), next_grab + file_interval)

            if not capture.grab():
                self._mark_disconnected("A stream olvasása megszakadt", count_reconnect=True)
                logger.warning("[%s] A stream megszakadt.", self.camera.name)
                return

            now = time.time()
            if now - last_decoded < self._interval:
                continue  # a puffer ürítve, de erre a képkockára nincs szükség

            ok, image = capture.retrieve()
            if not ok or image is None:
                if now - last_success > self.capture_config.read_timeout_seconds:
                    self._mark_disconnected(
                        "Időtúllépés: nem érkezett képkocka", count_reconnect=True
                    )
                    logger.warning(
                        "[%s] %.0f mp-ig nem érkezett képkocka.",
                        self.camera.name, self.capture_config.read_timeout_seconds,
                    )
                    return
                continue

            last_decoded = now
            last_success = now
            self._publish(self._resize(image, self.capture_config.resize_width))
