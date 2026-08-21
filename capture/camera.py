"""Egy kamera RTSP streamjének olvasása külön szálon.

A háttérszál folyamatosan üríti a dekóder pufferét (``grab``), és csak a
kívánt FPS ütemében dekódolja ki a képkockát (``retrieve``). Így a fogyasztó
mindig a legfrissebb képet kapja, nem pedig egy felgyűlt sor elejét.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from core.config import CameraConfig, CaptureConfig

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Frame:
    """Egy dekódolt képkocka a hozzá tartozó metaadatokkal."""

    camera_name: str
    image: np.ndarray
    timestamp: float
    index: int

    @property
    def age_seconds(self) -> float:
        return time.time() - self.timestamp

    @property
    def size(self) -> tuple[int, int]:
        height, width = self.image.shape[:2]
        return width, height


@dataclass
class StreamStats:
    """A stream futás közbeni állapota."""

    connected: bool = False
    frames_received: int = 0
    reconnects: int = 0
    fps: float = 0.0
    last_frame_at: float | None = None
    last_error: str | None = None


def configure_ffmpeg_options(capture_config: CaptureConfig) -> None:
    """FFmpeg opciók beállítása az OpenCV számára (RTSP transport, timeout).

    Az OpenCV ezt a környezeti változót a ``VideoCapture`` megnyitásakor
    olvassa, ezért a stream indítása előtt kell beállítani.
    """
    timeout_us = int(capture_config.open_timeout_seconds * 1_000_000)
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
        f"rtsp_transport;{capture_config.rtsp_transport}"
        f"|stimeout;{timeout_us}"
        f"|timeout;{timeout_us}"
    )


def open_capture(camera: CameraConfig, capture_config: CaptureConfig) -> cv2.VideoCapture:
    """VideoCapture megnyitása a kamera forrására."""
    configure_ffmpeg_options(capture_config)
    source: Any = camera.build_source()
    if isinstance(source, int):
        capture = cv2.VideoCapture(source)
    else:
        capture = cv2.VideoCapture(source, cv2.CAP_FFMPEG)
    if capture.isOpened():
        # Csak a legfrissebb képkocka érdekel minket.
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return capture


def _resize(image: np.ndarray, target_width: int | None) -> np.ndarray:
    if not target_width:
        return image
    height, width = image.shape[:2]
    if width == target_width:
        return image
    scale = target_width / float(width)
    return cv2.resize(image, (target_width, max(1, int(round(height * scale)))))


def grab_single_frame(
    camera: CameraConfig,
    capture_config: CaptureConfig,
) -> Frame | None:
    """Egyetlen képkocka beolvasása szál indítása nélkül (teszteléshez)."""
    capture = open_capture(camera, capture_config)
    try:
        if not capture.isOpened():
            logger.error("[%s] Nem sikerült megnyitni a streamet: %s", camera.name, camera.safe_source())
            return None
        deadline = time.time() + capture_config.read_timeout_seconds
        while time.time() < deadline:
            ok, image = capture.read()
            if ok and image is not None:
                return Frame(
                    camera_name=camera.name,
                    image=_resize(image, camera.resize_width),
                    timestamp=time.time(),
                    index=0,
                )
        logger.error("[%s] Időtúllépés képkocka olvasása közben.", camera.name)
        return None
    finally:
        capture.release()


class CameraStream:
    """Egy kamera streamjét olvasó, automatikusan újracsatlakozó háttérszál."""

    def __init__(self, camera: CameraConfig, capture_config: CaptureConfig) -> None:
        self.camera = camera
        self.capture_config = capture_config
        self._target_fps = camera.target_fps or capture_config.target_fps
        self._min_interval = 1.0 / self._target_fps if self._target_fps > 0 else 0.0

        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._frame_event = threading.Event()
        self._lock = threading.Lock()
        self._latest: Frame | None = None
        self._stats = StreamStats()

    # -- életciklus ---------------------------------------------------------
    @property
    def name(self) -> str:
        return self.camera.name

    def start(self) -> "CameraStream":
        if self._thread and self._thread.is_alive():
            return self
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name=f"camera-{self.camera.name}", daemon=True
        )
        self._thread.start()
        logger.info("[%s] Stream szál elindítva (%s)", self.camera.name, self.camera.safe_source())
        return self

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        self._frame_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None
        logger.info("[%s] Stream szál leállítva", self.camera.name)

    def __enter__(self) -> "CameraStream":
        return self.start()

    def __exit__(self, *exc_info: object) -> None:
        self.stop()

    # -- olvasás ------------------------------------------------------------
    @property
    def stats(self) -> StreamStats:
        with self._lock:
            return StreamStats(**vars(self._stats))

    @property
    def is_connected(self) -> bool:
        with self._lock:
            return self._stats.connected

    def read(self) -> Frame | None:
        """A legutóbbi képkocka (blokkolás nélkül); ``None``, ha még nincs."""
        with self._lock:
            return self._latest

    def wait_for_frame(self, timeout: float = 10.0) -> Frame | None:
        """Vár egy friss képkockára, majd visszaadja."""
        self._frame_event.clear()
        if self._frame_event.wait(timeout=timeout):
            return self.read()
        return None

    # -- belső ------------------------------------------------------------
    def _publish(self, image: np.ndarray) -> None:
        now = time.time()
        with self._lock:
            previous = self._stats.last_frame_at
            self._stats.frames_received += 1
            self._stats.last_frame_at = now
            self._stats.connected = True
            self._stats.last_error = None
            if previous is not None:
                delta = now - previous
                if delta > 0:
                    instant_fps = 1.0 / delta
                    # exponenciális mozgóátlag, hogy ne ugráljon a kijelzett FPS
                    self._stats.fps = (
                        instant_fps if self._stats.fps == 0.0
                        else 0.8 * self._stats.fps + 0.2 * instant_fps
                    )
            self._latest = Frame(
                camera_name=self.camera.name,
                image=image,
                timestamp=now,
                index=self._stats.frames_received,
            )
        self._frame_event.set()

    def _mark_disconnected(self, error: str) -> None:
        with self._lock:
            self._stats.connected = False
            self._stats.fps = 0.0
            self._stats.last_error = error

    def _run(self) -> None:
        delay = self.capture_config.reconnect_delay_seconds
        while not self._stop_event.is_set():
            capture = open_capture(self.camera, self.capture_config)
            if not capture.isOpened():
                capture.release()
                self._mark_disconnected("A stream megnyitása sikertelen")
                with self._lock:
                    self._stats.reconnects += 1
                logger.warning(
                    "[%s] Nem sikerült csatlakozni (%s). Újrapróbálkozás %.1f mp múlva.",
                    self.camera.name, self.camera.safe_source(), delay,
                )
                if self._stop_event.wait(delay):
                    break
                delay = min(delay * 2, self.capture_config.max_reconnect_delay_seconds)
                continue

            logger.info("[%s] Csatlakozva.", self.camera.name)
            delay = self.capture_config.reconnect_delay_seconds
            self._read_loop(capture)
            capture.release()

            if self._stop_event.is_set():
                break
            # Megszakadt stream: itt is várunk, mielőtt újra próbálkoznánk,
            # különben egy halott kamera végtelen ciklusba hajszolna minket.
            logger.info("[%s] Újracsatlakozás %.1f mp múlva.", self.camera.name, delay)
            if self._stop_event.wait(delay):
                break
            delay = min(delay * 2, self.capture_config.max_reconnect_delay_seconds)

        self._mark_disconnected("Leállítva")

    def _source_interval(self, capture: cv2.VideoCapture) -> float:
        """Fájl/webkamera forrásnál a natív FPS-hez igazított képkocka-időköz.

        Élő RTSP streamnél a ``grab`` a hálózat ütemében blokkol, ezért ott
        nincs szükség késleltetésre. Egy videófájl viszont maximális
        sebességgel olvasódna ki, ezért azt valós idejűre lassítjuk - így a
        teszt videó úgy viselkedik, mint egy igazi kamera.
        """
        source = self.camera.build_source()
        if isinstance(source, str) and source.startswith(("rtsp://", "rtmp://", "http://", "https://")):
            return 0.0
        native_fps = capture.get(cv2.CAP_PROP_FPS) or 0.0
        if native_fps <= 0 or native_fps > 240:
            return 0.0
        return 1.0 / native_fps

    def _read_loop(self, capture: cv2.VideoCapture) -> None:
        """Olvasás amíg a stream él; hiba esetén visszatér újracsatlakozáshoz."""
        last_decoded = 0.0
        last_success = time.time()
        source_interval = self._source_interval(capture)
        next_grab = time.time()
        while not self._stop_event.is_set():
            if source_interval:
                sleep_for = next_grab - time.time()
                if sleep_for > 0 and self._stop_event.wait(sleep_for):
                    return
                next_grab = max(time.time(), next_grab + source_interval)
            if not capture.grab():
                self._mark_disconnected("A stream olvasása megszakadt")
                with self._lock:
                    self._stats.reconnects += 1
                logger.warning("[%s] A stream megszakadt, újracsatlakozás...", self.camera.name)
                return

            now = time.time()
            if now - last_decoded < self._min_interval:
                # Puffer ürítve, de erre a képkockára nincs szükség.
                continue

            ok, image = capture.retrieve()
            if not ok or image is None:
                if now - last_success > self.capture_config.read_timeout_seconds:
                    self._mark_disconnected("Időtúllépés: nem érkezett képkocka")
                    with self._lock:
                        self._stats.reconnects += 1
                    logger.warning(
                        "[%s] %.0f mp-ig nem érkezett képkocka, újracsatlakozás...",
                        self.camera.name, self.capture_config.read_timeout_seconds,
                    )
                    return
                continue

            last_decoded = now
            last_success = now
            self._publish(_resize(image, self.camera.resize_width))
