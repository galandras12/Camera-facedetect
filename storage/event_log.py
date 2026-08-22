"""Eseménynapló írása debounce (cooldown) logikával.

Egy folyamatos jelenlét - például valaki hosszan áll a kamera előtt - minden
képkockán detekciót ad. Ha ezt mind elmentenénk, percenként több száz
bejegyzés keletkezne ugyanarról. Ezért a napló **típusonként és kameránként**
ritkít: ugyanaz az objektumtípus ugyanazon a kamerán legfeljebb
``storage.event_cooldown_seconds`` időnként (alapból percenként) kerül be.

Ugyanez vonatkozik az arcokra is, személynévre bontva: ha valaki új jelenik
meg, az akkor is bekerül, ha az objektum oldali ritkítás épp aktív.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Sequence

from core.config import StorageConfig
from detection.face_recognizer import FaceMatch, face_crop
from detection.object_detector import Detection
from storage.database import Database, DatabaseError
from storage.file_store import FileStore
from storage.models import UNKNOWN_PERSON, Event, FaceEvent

logger = logging.getLogger(__name__)

Annotator = Callable[[Any], Any]


@dataclass(frozen=True)
class EventLogStats:
    """Az eseménynapló írásának összegzése."""

    events_written: int = 0
    faces_written: int = 0
    events_skipped: int = 0
    errors: int = 0
    last_error: str | None = None


class EventLogger:
    """Detektálási eredményekből ír eseményeket az adatbázisba.

    Egy példány szolgálja ki az összes kamerát: a ritkítás kulcsai
    tartalmazzák a kamera nevét, így a kamerák nem zavarják egymást, a
    számlálók viszont egy helyen vannak.
    """

    def __init__(
        self,
        database: Database,
        config: StorageConfig,
        file_store: FileStore | None = None,
    ) -> None:
        self.database = database
        self.config = config
        self.file_store = file_store if file_store is not None else FileStore(config)
        self._lock = threading.Lock()
        self._last_seen: dict[tuple[str, str, str], float] = {}
        self._stats = EventLogStats()

    @property
    def stats(self) -> EventLogStats:
        with self._lock:
            return self._stats

    # -- ritkítás -----------------------------------------------------------
    def _is_due(self, kind: str, camera_name: str, key: str, now: float) -> bool:
        """Igaz, ha ez a fajta esemény újra menthető ezen a kamerán."""
        last = self._last_seen.get((kind, camera_name, key))
        return last is None or now - last >= self.config.event_cooldown_seconds

    def _mark(self, kind: str, camera_name: str, key: str, now: float) -> None:
        self._last_seen[(kind, camera_name, key)] = now

    def cooldown_remaining(self, kind: str, camera_name: str, key: str) -> float:
        """Mennyi idő van még hátra a következő mentésig (0 = mehet)."""
        with self._lock:
            last = self._last_seen.get((kind, camera_name, key))
        if last is None:
            return 0.0
        return max(0.0, self.config.event_cooldown_seconds - (time.time() - last))

    def reset(self) -> None:
        """Elfelejti a ritkítási időbélyegeket (teszteléshez, újrainduláshoz)."""
        with self._lock:
            self._last_seen.clear()

    # -- írás ---------------------------------------------------------------
    def record(
        self,
        camera_name: str,
        detections: Sequence[Detection],
        faces: Sequence[FaceMatch] = (),
        image: Any = None,
        annotate: Annotator | None = None,
        moment: datetime | None = None,
    ) -> list[int]:
        """Elmenti a friss detekciókat, a ritkítási szabályok szerint.

        :param image: a képkocka, amiből az esemény-kép készül
        :param annotate: opcionális kirajzolás (csak akkor fut le, ha tényleg
            mentünk - így a keretek rajzolása nem terheli az üres köröket)
        :returns: a létrehozott események azonosítói
        """
        if not detections and not faces:
            return []

        now = time.time()
        moment = moment or datetime.now()

        with self._lock:
            due_objects = self._due_objects(camera_name, detections, now)
            due_faces = self._due_faces(camera_name, faces, now)

            if not due_objects and not due_faces:
                self._stats = EventLogStats(
                    events_written=self._stats.events_written,
                    faces_written=self._stats.faces_written,
                    events_skipped=self._stats.events_skipped + 1,
                    errors=self._stats.errors,
                    last_error=self._stats.last_error,
                )
                return []

            # Ha csak arc miatt mentünk, kell egy "person" esemény, amihez az
            # arcok kapcsolódhatnak - és ennek a ritkítását is jegyezzük.
            if due_faces and "person" not in due_objects:
                person = _best_detection(detections, "person")
                due_objects["person"] = person.confidence if person else 0.0

            for label in due_objects:
                self._mark("object", camera_name, label, now)
            for face in due_faces:
                self._mark("face", camera_name, _person_key(face), now)

        image_path = self._save_event_image(camera_name, image, annotate, moment, due_objects)
        face_paths = self._save_face_images(camera_name, image, due_faces, moment)

        try:
            event_ids = self._write_rows(
                camera_name, due_objects, due_faces, image_path, moment, face_paths
            )
        except DatabaseError as error:
            with self._lock:
                self._stats = EventLogStats(
                    events_written=self._stats.events_written,
                    faces_written=self._stats.faces_written,
                    events_skipped=self._stats.events_skipped,
                    errors=self._stats.errors + 1,
                    last_error=str(error),
                )
            logger.error("[%s] Az esemény mentése sikertelen: %s", camera_name, error)
            return []

        with self._lock:
            self._stats = EventLogStats(
                events_written=self._stats.events_written + len(event_ids),
                faces_written=self._stats.faces_written + len(due_faces),
                events_skipped=self._stats.events_skipped,
                errors=self._stats.errors,
                last_error=self._stats.last_error,
            )

        logger.info(
            "[%s] Esemény mentve: %s%s",
            camera_name,
            ", ".join(sorted(due_objects)),
            f" | arcok: {', '.join(_person_key(face) for face in due_faces)}" if due_faces else "",
        )
        return event_ids

    def _due_objects(
        self, camera_name: str, detections: Sequence[Detection], now: float
    ) -> dict[str, float]:
        """Menthető objektumtípusok a legjobb magabiztossággal."""
        best: dict[str, float] = {}
        for detection in detections:
            if not self._is_due("object", camera_name, detection.label, now):
                continue
            best[detection.label] = max(best.get(detection.label, 0.0), detection.confidence)
        return best

    def _due_faces(
        self, camera_name: str, faces: Sequence[FaceMatch], now: float
    ) -> list[FaceMatch]:
        """Menthető arcok: személyenként a legjobb egyezés."""
        best: dict[str, FaceMatch] = {}
        for face in faces:
            key = _person_key(face)
            if not self._is_due("face", camera_name, key, now):
                continue
            current = best.get(key)
            if current is None or face.similarity > current.similarity:
                best[key] = face
        return list(best.values())

    def _save_event_image(
        self,
        camera_name: str,
        image: Any,
        annotate: Annotator | None,
        moment: datetime,
        due_objects: dict[str, float],
    ) -> str | None:
        """Egy kép készül eseménykörönként, amire az események hivatkoznak."""
        if image is None or not self.config.save_event_images:
            return None
        annotated = annotate(image) if annotate is not None else image
        label = max(due_objects, key=due_objects.get) if due_objects else ""
        path = self.file_store.save_event_image(camera_name, annotated, moment, label)
        return str(path) if path else None

    def _save_face_images(
        self,
        camera_name: str,
        image: Any,
        faces: list[FaceMatch],
        moment: datetime,
    ) -> dict[str, str]:
        """Kép minden arc eseményhez, ha az arcfelismerő nem mentett egyet.

        Az arcfelismerőnek saját ritkítása van (ismert arcról óránként egy
        kép), az eseményhez viszont mindig jó, ha van mit megnézni a webes
        felületen - ilyenkor az esemény mappájába mentünk egy kivágást.
        """
        paths: dict[str, str] = {}
        if image is None or not self.config.save_event_images:
            return paths

        for face in faces:
            key = _person_key(face)
            if face.saved_path:
                paths[key] = face.saved_path
                continue
            crop = face_crop(image, face.bbox)
            saved = self.file_store.save_face_image(crop, key, moment, camera_name)
            if saved:
                paths[key] = str(saved)
        return paths

    def _write_rows(
        self,
        camera_name: str,
        due_objects: dict[str, float],
        due_faces: list[FaceMatch],
        image_path: str | None,
        moment: datetime,
        face_paths: dict[str, str] | None = None,
    ) -> list[int]:
        """Az események és a hozzájuk tartozó arcok beírása egy tranzakcióban."""
        with self.database.session() as session:
            events: dict[str, Event] = {}
            for label, confidence in sorted(due_objects.items()):
                event = Event(
                    camera_id=camera_name,
                    timestamp=moment,
                    object_type=label,
                    confidence=float(confidence),
                    image_path=image_path,
                )
                session.add(event)
                events[label] = event

            # Az arcok a személy eseményhez kapcsolódnak (ha nincs, az elsőhöz).
            parent = events.get("person") or next(iter(events.values()), None)
            for face in due_faces:
                if parent is None:
                    break
                key = _person_key(face)
                session.add(
                    FaceEvent(
                        event=parent,
                        person_name=key,
                        similarity=float(face.similarity),
                        image_path=(face_paths or {}).get(key, face.saved_path),
                    )
                )

            session.flush()
            return [event.id for event in events.values()]


def _person_key(face: FaceMatch) -> str:
    """Az arc adatbázisbeli neve: a személy neve vagy ``unknown``."""
    return face.person_name or UNKNOWN_PERSON


def _best_detection(detections: Sequence[Detection], label: str) -> Detection | None:
    matching = [detection for detection in detections if detection.label == label]
    if not matching:
        return None
    return max(matching, key=lambda detection: detection.confidence)
