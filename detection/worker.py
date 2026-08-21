"""Detektáló worker: a modellt a kameraolvasástól külön szálon futtatja.

Miért külön szál kameránként?
-----------------------------
A YOLO futása egy CPU-n 100-300 ms is lehet képkockánként. Ha ez a kamera
olvasó szálában futna, a stream olvasása megállna a modell idejére, és a
dekóder puffere feltorlódna. Ezért minden kamera kap egy saját detektáló
szálat és egy saját, egy elemű sort a ``FrameStore``-ból: a kamera csak
beteszi a friss képkockát a sorba, és megy tovább.

Miért kameránként külön szál és külön modell példány?
----------------------------------------------------
Így a kamerák detektálása független: az egyik kamera lassú képkockája nem
tartja fel a másikat. Az ultralytics ``predict`` hívása ráadásul nem
szálbiztos, tehát közös modell példány esetén zárral kellene sorosítani -
ami pont a függetlenséget szüntetné meg. A ``yolov8n`` súlyfájl néhány MB,
így a kameránkénti külön példány ára elenyésző.

A szálak (és nem processzek) melletti érv ugyanaz, mint a kameráknál: a
PyTorch a számítás idejére elengedi a GIL-t, a képkockák átadása pedig
processzhatáron át többmegabájtos másolást jelentene képkockánként.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, TYPE_CHECKING

from capture.camera import Frame
from core.config import DetectionConfig
from detection.face_embedder import FaceModelError
from detection.face_recognizer import FaceMatch, FaceRecognizer
from detection.object_detector import Detection, DetectorError, ObjectDetector

if TYPE_CHECKING:  # csak típusjelöléshez, hogy ne legyen körkörös import
    from storage.event_log import EventLogger

logger = logging.getLogger(__name__)

_IDLE_TIMEOUT = 0.5
_ERROR_BACKOFF = 2.0


@dataclass(frozen=True)
class DetectionResult:
    """Egy képkockán végzett detektálás eredménye."""

    camera_name: str
    detections: tuple[Detection, ...]
    frame_index: int
    frame_timestamp: float
    duration_ms: float
    faces: tuple[FaceMatch, ...] = ()
    created_at: float = field(default_factory=time.time)

    @property
    def age_seconds(self) -> float:
        return time.time() - self.created_at

    @property
    def labels(self) -> list[str]:
        return [detection.label for detection in self.detections]

    def summary(self) -> dict[str, int]:
        """Osztályonkénti darabszám, pl. ``{"person": 2, "dog": 1}``."""
        counts: dict[str, int] = {}
        for detection in self.detections:
            counts[detection.label] = counts.get(detection.label, 0) + 1
        return counts

    @property
    def person_boxes(self) -> list[tuple[int, int, int, int]]:
        """A "person" találatok dobozai - ezeken fut az arcfelismerés."""
        return [d.bbox for d in self.detections if d.category == "person"]

    @property
    def known_names(self) -> list[str]:
        return sorted({face.person_name for face in self.faces if face.person_name})

    @property
    def unknown_faces(self) -> int:
        return sum(1 for face in self.faces if not face.is_known)


@dataclass(frozen=True)
class DetectionStats:
    """A worker futásának összegzése."""

    running: bool = False
    model_loaded: bool = False
    frames_processed: int = 0
    frames_skipped: int = 0
    detections_found: int = 0
    errors: int = 0
    average_ms: float = 0.0
    last_error: str | None = None
    faces_enabled: bool = False
    faces_found: int = 0
    known_faces: int = 0
    unknown_faces: int = 0
    last_face_error: str | None = None


class DetectionResultStore:
    """Szálbiztos tároló a kameránkénti legutóbbi detektálási eredménynek."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._results: dict[str, DetectionResult] = {}

    def publish(self, result: DetectionResult) -> None:
        with self._lock:
            self._results[result.camera_name] = result

    def get(self, camera_name: str) -> DetectionResult | None:
        with self._lock:
            return self._results.get(camera_name)

    def snapshot(self) -> dict[str, DetectionResult]:
        with self._lock:
            return dict(self._results)

    def clear(self, camera_name: str) -> None:
        with self._lock:
            self._results.pop(camera_name, None)


class DetectionWorker:
    """Egy kamera képkockáit dolgozza fel saját szálon, saját modellel."""

    def __init__(
        self,
        camera_name: str,
        frames: "queue.Queue[Frame]",
        detector: ObjectDetector,
        config: DetectionConfig,
        results: DetectionResultStore | None = None,
        face_recognizer: FaceRecognizer | None = None,
        event_logger: "EventLogger | None" = None,
        annotate: "Callable[[Any, list, list], Any] | None" = None,
    ) -> None:
        """:param event_logger: eseménynapló; ``None`` = nem naplózunk adatbázisba.
        :param annotate: ``(kép, detekciók, arcok) -> kép`` az esemény-képhez;
            csak akkor fut le, ha tényleg mentünk.
        """
        self.camera_name = camera_name
        self.frames = frames
        self.detector = detector
        self.config = config
        self.results = results if results is not None else DetectionResultStore()
        self.face_recognizer = face_recognizer
        self.event_logger = event_logger
        self.annotate = annotate

        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._stats = DetectionStats()

    # -- életciklus ---------------------------------------------------------
    def start(self) -> "DetectionWorker":
        if self._thread and self._thread.is_alive():
            return self
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name=f"detect-{self.camera_name}", daemon=True
        )
        self._thread.start()
        return self

    def request_stop(self) -> None:
        """Jelez a szálnak, hogy álljon le - de nem vár rá."""
        self._stop_event.set()

    def stop(self, timeout: float = 5.0) -> None:
        """Leállítja a szálat és megvárja a befejeződését."""
        self.request_stop()
        thread = self._thread
        self._thread = None
        if thread and thread.is_alive():
            thread.join(timeout=timeout)
            if thread.is_alive():
                logger.warning(
                    "[%s] A detektáló szál még dolgozik (%.0f mp). "
                    "Démon szál, a folyamattal együtt megszűnik.",
                    self.camera_name, timeout,
                )
                return
        with self._lock:
            self._stats = replace(self._stats, running=False)
        logger.info("[%s] Detektáló szál leállítva", self.camera_name)

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    @property
    def stats(self) -> DetectionStats:
        with self._lock:
            return self._stats

    def latest(self) -> DetectionResult | None:
        return self.results.get(self.camera_name)

    # -- futás --------------------------------------------------------------
    def _run(self) -> None:
        with self._lock:
            self._stats = replace(self._stats, running=True)

        try:
            self.detector.load()
        except DetectorError as error:
            logger.error("[%s] A detektálás nem indul: %s", self.camera_name, error)
            with self._lock:
                self._stats = replace(
                    self._stats, running=False, model_loaded=False, last_error=str(error)
                )
            return

        with self._lock:
            self._stats = replace(self._stats, model_loaded=True)

        if self.face_recognizer is not None:
            try:
                self.face_recognizer.load()
                with self._lock:
                    self._stats = replace(self._stats, faces_enabled=True)
                logger.info(
                    "[%s] Arcfelismerés bekapcsolva (ismert arcok: %s).",
                    self.camera_name,
                    ", ".join(self.face_recognizer.known_names) or "még nincs",
                )
            except FaceModelError as error:
                # Az objektumfelismerés ettől még mehet tovább.
                logger.error("[%s] Az arcfelismerés nem indul: %s", self.camera_name, error)
                self.face_recognizer = None
                with self._lock:
                    self._stats = replace(
                        self._stats, faces_enabled=False, last_face_error=str(error)
                    )

        logger.info("[%s] Detektálás elindult.", self.camera_name)

        received = 0
        while not self._stop_event.is_set():
            try:
                frame = self.frames.get(timeout=_IDLE_TIMEOUT)
            except queue.Empty:
                continue

            received += 1
            # Minden N. képkockát dolgozzuk fel (detection.frame_sample_rate).
            if received % self.config.frame_sample_rate != 0:
                with self._lock:
                    self._stats = replace(
                        self._stats, frames_skipped=self._stats.frames_skipped + 1
                    )
                continue

            self._process(frame)

        with self._lock:
            self._stats = replace(self._stats, running=False)

    def _process(self, frame: Frame) -> None:
        started = time.perf_counter()
        try:
            detections = self.detector.detect(frame.image)
        except DetectorError as error:
            logger.error("[%s] Detektálási hiba: %s", self.camera_name, error)
            with self._lock:
                self._stats = replace(
                    self._stats, errors=self._stats.errors + 1, last_error=str(error)
                )
            # Rövid szünet, hogy egy tartós hiba ne pörgesse a CPU-t.
            self._stop_event.wait(_ERROR_BACKOFF)
            return

        faces = self._recognize_faces(frame, detections)
        self._log_events(frame, detections, faces)
        duration_ms = (time.perf_counter() - started) * 1000
        self.results.publish(
            DetectionResult(
                camera_name=self.camera_name,
                detections=tuple(detections),
                frame_index=frame.index,
                frame_timestamp=frame.timestamp,
                duration_ms=duration_ms,
                faces=tuple(faces),
            )
        )

        with self._lock:
            processed = self._stats.frames_processed + 1
            known = sum(1 for face in faces if face.is_known)
            # futó átlag, hogy egyetlen kiugró érték se torzítsa
            average = self._stats.average_ms + (duration_ms - self._stats.average_ms) / processed
            self._stats = replace(
                self._stats,
                frames_processed=processed,
                detections_found=self._stats.detections_found + len(detections),
                average_ms=average,
                last_error=None,
                faces_found=self._stats.faces_found + len(faces),
                known_faces=self._stats.known_faces + known,
                unknown_faces=self._stats.unknown_faces + (len(faces) - known),
            )

    def _recognize_faces(self, frame: Frame, detections: list[Detection]) -> list[FaceMatch]:
        """Arcfelismerés a "person" találatok kivágásain.

        Ugyanabban a szálban fut, mint az objektumfelismerés: az arcokhoz
        előbb tudni kell, hol vannak az emberek. A kamerák így is függetlenek
        maradnak egymástól, mert szálanként egy kamerát szolgálunk ki.
        """
        if self.face_recognizer is None:
            return []
        person_boxes = [d.bbox for d in detections if d.category == "person"]
        if not person_boxes:
            return []

        try:
            faces = self.face_recognizer.recognize(frame.image, person_boxes, self.camera_name)
        except FaceModelError as error:
            logger.error("[%s] Arcfelismerési hiba: %s", self.camera_name, error)
            with self._lock:
                self._stats = replace(self._stats, last_face_error=str(error))
            return []

        for face in faces:
            if face.is_known:
                logger.debug(
                    "[%s] Ismert arc a képen: %s (%d%%)",
                    self.camera_name, face.person_name, face.percent,
                )
        return faces

    def _log_events(
        self, frame: Frame, detections: list[Detection], faces: list[FaceMatch]
    ) -> None:
        """Az eseménynapló írása - a ritkítást maga a napló végzi."""
        if self.event_logger is None or (not detections and not faces):
            return
        annotate = None
        if self.annotate is not None:
            # A napló csak akkor hívja meg, ha tényleg ment - így a keretek
            # kirajzolása nem terheli a ritkítás miatt kihagyott köröket.
            def annotate(image, _draw=self.annotate, _d=detections, _f=faces):
                return _draw(image, _d, _f)

        try:
            self.event_logger.record(
                self.camera_name,
                detections,
                faces,
                image=frame.image,
                annotate=annotate,
            )
        except Exception as error:  # az adatbázis hibája ne állítsa le a felismerést
            logger.error("[%s] Eseménynapló hiba: %s", self.camera_name, error)
