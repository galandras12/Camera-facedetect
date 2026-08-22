"""Konfiguráció betöltése YAML fájlból, környezeti változó feloldással.

A projektben nincs hardcode-olt beállítás: minden érték a ``config.yaml``-ből
jön, a titkok (kamera felhasználónév/jelszó) pedig ``${VALTOZO}``
hivatkozásokon keresztül a környezetből (``.env``) oldódnak fel.

A betöltés eredménye egy validált ``AppConfig`` dataclass fa:

    AppConfig
      ├─ cameras: list[CameraConfig]
      ├─ detection: DetectionConfig
      └─ storage: StorageConfig
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote, urlsplit, urlunsplit

import yaml

# ${VALTOZO} vagy ${VALTOZO:-alapertelmezes}
_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")

_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


class ConfigError(Exception):
    """Hibás vagy hiányos konfiguráció."""


# ---------------------------------------------------------------------------
# Segédfüggvények
# ---------------------------------------------------------------------------
def _expand_env(value: str, *, where: str) -> str:
    """``${VALTOZO}`` hivatkozások feloldása egy string értékben."""

    def replace(match: re.Match[str]) -> str:
        name, default = match.group(1), match.group(2)
        env_value = os.environ.get(name)
        if env_value is not None:
            return env_value
        if default is not None:
            return default
        raise ConfigError(
            f"Hiányzó környezeti változó: {name} (hivatkozás helye: {where}). "
            "Add meg a .env fájlban vagy a shell környezetben."
        )

    return _ENV_PATTERN.sub(replace, value)


def _expand_tree(node: Any, *, where: str = "config") -> Any:
    """Rekurzívan feloldja a környezeti változókat a teljes config fában."""
    if isinstance(node, str):
        return _expand_env(node, where=where)
    if isinstance(node, dict):
        return {key: _expand_tree(val, where=f"{where}.{key}") for key, val in node.items()}
    if isinstance(node, list):
        return [_expand_tree(val, where=f"{where}[{idx}]") for idx, val in enumerate(node)]
    return node


def _section(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key) or {}
    if not isinstance(value, dict):
        raise ConfigError(f"A '{key}' szekciónak objektumnak kell lennie.")
    return value


def _reject_unknown(data: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = set(data) - allowed
    if unknown:
        raise ConfigError(
            f"{where}: ismeretlen kulcs(ok): {', '.join(sorted(unknown))}. "
            f"Engedélyezett kulcsok: {', '.join(sorted(allowed))}"
        )


def _positive_number(data: dict[str, Any], key: str, default: float, where: str) -> float:
    raw = data.get(key, default)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ConfigError(f"{where}.{key} számot vár, kapott: {raw!r}") from None
    if value <= 0:
        raise ConfigError(f"{where}.{key} pozitív szám legyen, kapott: {raw!r}")
    return value


def _positive_int(data: dict[str, Any], key: str, default: int, where: str) -> int:
    raw = data.get(key, default)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ConfigError(f"{where}.{key} egész számot vár, kapott: {raw!r}") from None
    if value < 1:
        raise ConfigError(f"{where}.{key} legalább 1 legyen, kapott: {raw!r}")
    return value


def _confidence(data: dict[str, Any], key: str, default: float, where: str) -> float:
    raw = data.get(key, default)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ConfigError(f"{where}.{key} számot vár, kapott: {raw!r}") from None
    if not 0.0 < value <= 1.0:
        raise ConfigError(f"{where}.{key} 0 és 1 közötti érték legyen, kapott: {raw!r}")
    return value


def _resolve_sqlite_url(url: str, base_dir: Path) -> str:
    """A relatív SQLite útvonalat a config.yaml mappájához igazítja.

    Enélkül az adatbázis oda kerülne, ahonnan éppen indítjuk a programot -
    a többi mentési útvonal viszont a config mappájához képest oldódik fel.
    """
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return url
    raw = url[len(prefix) :]
    if not raw or raw == ":memory:" or raw.startswith("/"):
        return url
    return f"{prefix}{(base_dir / raw).as_posix()}"


def _resolve_path(value: Any, base_dir: Path) -> Path:
    path = Path(str(value)).expanduser()
    return path if path.is_absolute() else base_dir / path


# ---------------------------------------------------------------------------
# Kamera
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CameraConfig:
    """Egy kamera beállításai.

    Az ``rtsp_url`` megadható hitelesítő adatokkal együtt, vagy nélkülük -
    utóbbi esetben a ``username``/``password`` mezőkből épül be az URL-be.
    """

    name: str
    rtsp_url: str
    username: str | None = None
    password: str | None = None
    enabled: bool = True
    description: str = ""

    _ALLOWED_KEYS = {"name", "rtsp_url", "username", "password", "enabled", "description"}

    def build_url(self) -> str:
        """A teljes, hitelesítő adatokkal kiegészített RTSP URL."""
        parts = urlsplit(self.rtsp_url)
        if parts.username or not self.username:
            return self.rtsp_url
        credentials = quote(self.username, safe="")
        if self.password:
            credentials += f":{quote(self.password, safe='')}"
        host = parts.hostname or ""
        if parts.port:
            host = f"{host}:{parts.port}"
        return urlunsplit(
            (parts.scheme, f"{credentials}@{host}", parts.path, parts.query, parts.fragment)
        )

    def safe_url(self) -> str:
        """Naplózásra alkalmas URL: a jelszó kimaszkolva."""
        return re.sub(r"(://[^:/@]+:)[^@]*(@)", r"\1***\2", self.build_url())

    @classmethod
    def from_dict(cls, data: Any, index: int) -> "CameraConfig":
        where = f"cameras[{index}]"
        if not isinstance(data, dict):
            raise ConfigError(f"{where}: a kamera bejegyzésnek objektumnak kell lennie.")
        _reject_unknown(data, cls._ALLOWED_KEYS, where)

        name = str(data.get("name", "")).strip()
        if not name:
            raise ConfigError(f"{where}.name kötelező és nem lehet üres.")

        rtsp_url = str(data.get("rtsp_url", "")).strip()
        if not rtsp_url:
            raise ConfigError(f"{where}.rtsp_url kötelező (pl. rtsp://192.168.0.101:554/stream1).")
        if not rtsp_url.startswith(("rtsp://", "rtsps://")):
            raise ConfigError(f"{where}.rtsp_url 'rtsp://' vagy 'rtsps://' előtaggal kezdődjön.")

        return cls(
            name=name,
            rtsp_url=rtsp_url,
            username=data.get("username") or None,
            password=data.get("password") or None,
            enabled=bool(data.get("enabled", True)),
            description=str(data.get("description", "")),
        )


# ---------------------------------------------------------------------------
# Stream olvasás
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CaptureConfig:
    """Az RTSP stream olvasásának beállításai."""

    target_fps: float = 10.0
    rtsp_transport: str = "tcp"
    open_timeout_seconds: float = 10.0
    read_timeout_seconds: float = 15.0
    reconnect_delay_seconds: float = 5.0
    resize_width: int | None = 1280

    _ALLOWED_KEYS = {
        "target_fps", "rtsp_transport", "open_timeout_seconds",
        "read_timeout_seconds", "reconnect_delay_seconds", "resize_width",
    }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CaptureConfig":
        where = "capture"
        _reject_unknown(data, cls._ALLOWED_KEYS, where)
        defaults = cls()

        transport = str(data.get("rtsp_transport", defaults.rtsp_transport)).lower()
        if transport not in ("tcp", "udp"):
            raise ConfigError(
                f"{where}.rtsp_transport értéke 'tcp' vagy 'udp' lehet, kapott: {transport!r}"
            )

        resize_width: int | None = None
        raw_width = data.get("resize_width", defaults.resize_width)
        if raw_width not in (None, "", 0):
            try:
                resize_width = int(raw_width)
            except (TypeError, ValueError):
                raise ConfigError(f"{where}.resize_width egész számot vár, kapott: {raw_width!r}") from None
            if resize_width <= 0:
                raise ConfigError(f"{where}.resize_width pozitív egész legyen, kapott: {raw_width!r}")

        return cls(
            target_fps=_positive_number(data, "target_fps", defaults.target_fps, where),
            rtsp_transport=transport,
            open_timeout_seconds=_positive_number(
                data, "open_timeout_seconds", defaults.open_timeout_seconds, where
            ),
            read_timeout_seconds=_positive_number(
                data, "read_timeout_seconds", defaults.read_timeout_seconds, where
            ),
            reconnect_delay_seconds=_positive_number(
                data, "reconnect_delay_seconds", defaults.reconnect_delay_seconds, where
            ),
            resize_width=resize_width,
        )


# ---------------------------------------------------------------------------
# Webes felület
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class WebConfig:
    """A FastAPI szerver és az MJPEG stream beállításai."""

    host: str = "127.0.0.1"
    port: int = 8000
    stream_fps: float = 10.0
    jpeg_quality: int = 80
    events_page_size: int = 24
    unknown_alert_minutes: float = 5.0

    _ALLOWED_KEYS = {
        "host", "port", "stream_fps", "jpeg_quality", "events_page_size",
        "unknown_alert_minutes",
    }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WebConfig":
        where = "web"
        _reject_unknown(data, cls._ALLOWED_KEYS, where)
        defaults = cls()

        raw_port = data.get("port", defaults.port)
        try:
            port = int(raw_port)
        except (TypeError, ValueError):
            raise ConfigError(f"{where}.port egész számot vár, kapott: {raw_port!r}") from None
        if not 1 <= port <= 65535:
            raise ConfigError(f"{where}.port 1 és 65535 közötti legyen, kapott: {raw_port!r}")

        raw_quality = data.get("jpeg_quality", defaults.jpeg_quality)
        try:
            jpeg_quality = int(raw_quality)
        except (TypeError, ValueError):
            raise ConfigError(f"{where}.jpeg_quality egész számot vár, kapott: {raw_quality!r}") from None
        if not 1 <= jpeg_quality <= 100:
            raise ConfigError(
                f"{where}.jpeg_quality 1 és 100 közötti legyen, kapott: {raw_quality!r}"
            )

        page_size = _positive_int(data, "events_page_size", defaults.events_page_size, where)
        if page_size > 200:
            raise ConfigError(f"{where}.events_page_size legfeljebb 200 lehet, kapott: {page_size}")

        return cls(
            host=str(data.get("host", defaults.host)),
            port=port,
            stream_fps=_positive_number(data, "stream_fps", defaults.stream_fps, where),
            jpeg_quality=jpeg_quality,
            events_page_size=page_size,
            unknown_alert_minutes=_positive_number(
                data, "unknown_alert_minutes", defaults.unknown_alert_minutes, where
            ),
        )


# ---------------------------------------------------------------------------
# Detektálás (a beállításokat a 3-4. fázis fogja használni)
# ---------------------------------------------------------------------------
DEFAULT_DETECTION_CLASSES = ("person", "cat", "dog", "car")


def _parse_color(value: Any, where: str) -> tuple[int, int, int]:
    """Szín feloldása "#RRGGBB" alakból OpenCV BGR hármassá."""
    text = str(value).strip().lstrip("#")
    if len(text) != 6:
        raise ConfigError(f"{where} formátuma '#RRGGBB' legyen, kapott: {value!r}")
    try:
        red, green, blue = (int(text[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        raise ConfigError(f"{where} nem érvényes hexadecimális szín: {value!r}") from None
    return blue, green, red


@dataclass(frozen=True)
class DetectionConfig:
    """Detektálási beállítások (YOLOv8 objektumfelismerés).

    A küszöbök három kategóriára bonthatók (személy / állat / egyéb objektum),
    és osztályonként külön is felülírhatók a ``class_confidence`` mezővel.
    """

    enabled: bool = True
    model_path: str = "yolov8n.pt"
    device: str = "cpu"
    classes: tuple[str, ...] = DEFAULT_DETECTION_CLASSES
    frame_sample_rate: int = 5
    object_confidence: float = 0.4
    person_confidence: float = 0.5
    animal_confidence: float = 0.4
    class_confidence: tuple[tuple[str, float], ...] = ()
    max_detections: int = 20
    draw_boxes: bool = True
    box_color: tuple[int, int, int] = (0, 215, 255)  # BGR: borostyánsárga
    overlay_max_age_seconds: float = 2.0
    min_detection_interval_seconds: float = 2.0

    _ALLOWED_KEYS = {
        "enabled", "model_path", "device", "classes", "frame_sample_rate",
        "object_confidence", "person_confidence", "animal_confidence",
        "class_confidence", "max_detections", "draw_boxes", "box_color",
        "overlay_max_age_seconds", "min_detection_interval_seconds",
    }

    @property
    def class_thresholds(self) -> dict[str, float]:
        """Osztályonkénti küszöb felülírások szótárként."""
        return dict(self.class_confidence)

    def confidence_for(self, label: str, category: str) -> float:
        """A használandó küszöb egy osztályhoz.

        Sorrend: osztályonkénti felülírás > kategória küszöb (person / animal)
        > általános objektum küszöb.
        """
        override = self.class_thresholds.get(label)
        if override is not None:
            return override
        if category == "person":
            return self.person_confidence
        if category == "animal":
            return self.animal_confidence
        return self.object_confidence

    @property
    def min_confidence(self) -> float:
        """A legkisebb érvényes küszöb - eddig érdemes a modellt engedni."""
        values = [self.object_confidence, self.person_confidence, self.animal_confidence]
        values.extend(self.class_thresholds.values())
        return min(values)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DetectionConfig":
        where = "detection"
        _reject_unknown(data, cls._ALLOWED_KEYS, where)
        defaults = cls()

        raw_rate = data.get("frame_sample_rate", defaults.frame_sample_rate)
        try:
            frame_sample_rate = int(raw_rate)
        except (TypeError, ValueError):
            raise ConfigError(f"{where}.frame_sample_rate egész számot vár, kapott: {raw_rate!r}") from None
        if frame_sample_rate < 1:
            raise ConfigError(
                f"{where}.frame_sample_rate legalább 1 legyen (1 = minden képkocka), kapott: {raw_rate!r}"
            )

        raw_classes = data.get("classes", list(defaults.classes))
        if not isinstance(raw_classes, list) or not raw_classes:
            raise ConfigError(
                f"{where}.classes nem üres lista legyen, pl. [\"person\", \"dog\"]. "
                f"Kapott: {raw_classes!r}"
            )
        classes = tuple(str(item).strip().lower() for item in raw_classes)
        if any(not item for item in classes):
            raise ConfigError(f"{where}.classes nem tartalmazhat üres nevet.")

        raw_overrides = data.get("class_confidence", {})
        if not isinstance(raw_overrides, dict):
            raise ConfigError(
                f"{where}.class_confidence objektum legyen (osztálynév: küszöb), kapott: {raw_overrides!r}"
            )
        class_confidence = tuple(
            (str(label).strip().lower(), _confidence(raw_overrides, label, 0.0, f"{where}.class_confidence"))
            for label in raw_overrides
        )
        unknown_overrides = {label for label, _ in class_confidence} - set(classes)
        if unknown_overrides:
            raise ConfigError(
                f"{where}.class_confidence olyan osztályra hivatkozik, ami nincs a "
                f"{where}.classes listában: {', '.join(sorted(unknown_overrides))}"
            )

        raw_max = data.get("max_detections", defaults.max_detections)
        try:
            max_detections = int(raw_max)
        except (TypeError, ValueError):
            raise ConfigError(f"{where}.max_detections egész számot vár, kapott: {raw_max!r}") from None
        if max_detections < 1:
            raise ConfigError(f"{where}.max_detections legalább 1 legyen, kapott: {raw_max!r}")

        device = str(data.get("device", defaults.device)).strip()
        if not device:
            raise ConfigError(f"{where}.device nem lehet üres (pl. 'cpu' vagy 'cuda').")

        model_path = str(data.get("model_path", defaults.model_path)).strip()
        if not model_path:
            raise ConfigError(f"{where}.model_path nem lehet üres (pl. 'yolov8n.pt').")

        return cls(
            enabled=bool(data.get("enabled", defaults.enabled)),
            model_path=model_path,
            device=device,
            classes=classes,
            frame_sample_rate=frame_sample_rate,
            object_confidence=_confidence(data, "object_confidence", defaults.object_confidence, where),
            person_confidence=_confidence(data, "person_confidence", defaults.person_confidence, where),
            animal_confidence=_confidence(data, "animal_confidence", defaults.animal_confidence, where),
            class_confidence=class_confidence,
            max_detections=max_detections,
            draw_boxes=bool(data.get("draw_boxes", defaults.draw_boxes)),
            box_color=(
                _parse_color(data["box_color"], f"{where}.box_color")
                if "box_color" in data
                else defaults.box_color
            ),
            overlay_max_age_seconds=_positive_number(
                data, "overlay_max_age_seconds", defaults.overlay_max_age_seconds, where
            ),
            min_detection_interval_seconds=_positive_number(
                data, "min_detection_interval_seconds", defaults.min_detection_interval_seconds, where
            ),
        )


# ---------------------------------------------------------------------------
# Arcfelismerés
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FaceConfig:
    """Arcfelismerés és arcmentés beállításai.

    A felismerés az InsightFace (ArcFace) modellcsomagjaira épül; a
    ``model_pack`` választja ki, melyik legyen: a ``buffalo_s`` gyorsabb,
    a ``buffalo_l`` pontosabb.
    """

    enabled: bool = True
    model_pack: str = "buffalo_s"
    device: str = "cpu"
    det_size: int = 320
    detection_confidence: float = 0.5
    match_threshold: float = 0.45
    min_face_size: int = 40
    crop_margin: float = 0.15
    save_unknown: bool = True
    save_known: bool = True
    unknown_save_interval_seconds: float = 30.0
    known_save_interval_minutes: float = 60.0
    draw_boxes: bool = True
    known_color: tuple[int, int, int] = (118, 230, 0)   # BGR: zöld
    unknown_color: tuple[int, int, int] = (82, 82, 255)  # BGR: piros
    cache_file: Path = Path("faces/known/.embeddings.pkl")

    _ALLOWED_KEYS = {
        "enabled", "model_pack", "device", "det_size", "detection_confidence",
        "match_threshold", "min_face_size", "crop_margin", "save_unknown",
        "save_known", "unknown_save_interval_seconds", "known_save_interval_minutes",
        "draw_boxes", "known_color", "unknown_color", "cache_file",
    }

    @property
    def known_save_interval_seconds(self) -> float:
        return self.known_save_interval_minutes * 60.0

    @classmethod
    def from_dict(cls, data: dict[str, Any], base_dir: Path) -> "FaceConfig":
        where = "faces"
        _reject_unknown(data, cls._ALLOWED_KEYS, where)
        defaults = cls()

        model_pack = str(data.get("model_pack", defaults.model_pack)).strip()
        if not model_pack:
            raise ConfigError(f"{where}.model_pack nem lehet üres (pl. 'buffalo_s').")

        device = str(data.get("device", defaults.device)).strip()
        if not device:
            raise ConfigError(f"{where}.device nem lehet üres (pl. 'cpu').")

        det_size = _positive_int(data, "det_size", defaults.det_size, where)
        min_face_size = _positive_int(data, "min_face_size", defaults.min_face_size, where)

        raw_margin = data.get("crop_margin", defaults.crop_margin)
        try:
            crop_margin = float(raw_margin)
        except (TypeError, ValueError):
            raise ConfigError(f"{where}.crop_margin számot vár, kapott: {raw_margin!r}") from None
        if not 0.0 <= crop_margin <= 1.0:
            raise ConfigError(
                f"{where}.crop_margin 0 és 1 közötti arány legyen, kapott: {raw_margin!r}"
            )

        return cls(
            enabled=bool(data.get("enabled", defaults.enabled)),
            model_pack=model_pack,
            device=device,
            det_size=det_size,
            detection_confidence=_confidence(
                data, "detection_confidence", defaults.detection_confidence, where
            ),
            match_threshold=_confidence(data, "match_threshold", defaults.match_threshold, where),
            min_face_size=min_face_size,
            crop_margin=crop_margin,
            save_unknown=bool(data.get("save_unknown", defaults.save_unknown)),
            save_known=bool(data.get("save_known", defaults.save_known)),
            unknown_save_interval_seconds=_positive_number(
                data, "unknown_save_interval_seconds", defaults.unknown_save_interval_seconds, where
            ),
            known_save_interval_minutes=_positive_number(
                data, "known_save_interval_minutes", defaults.known_save_interval_minutes, where
            ),
            draw_boxes=bool(data.get("draw_boxes", defaults.draw_boxes)),
            known_color=(
                _parse_color(data["known_color"], f"{where}.known_color")
                if "known_color" in data
                else defaults.known_color
            ),
            unknown_color=(
                _parse_color(data["unknown_color"], f"{where}.unknown_color")
                if "unknown_color" in data
                else defaults.unknown_color
            ),
            cache_file=_resolve_path(data.get("cache_file", defaults.cache_file), base_dir),
        )


# ---------------------------------------------------------------------------
# Mentési útvonalak
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class StorageConfig:
    """Mentési útvonalak és adatbázis elérés.

    A relatív útvonalak a ``config.yaml`` mappájához képest oldódnak fel.
    """

    database_url: str = "sqlite:///data/surveillance.db"
    events_dir: Path = Path("events")
    faces_dir: Path = Path("faces")
    known_faces_dir: Path = Path("faces/known")
    unknown_faces_dir: Path = Path("faces/unknown")
    save_events: bool = True
    save_event_images: bool = True
    event_cooldown_seconds: float = 60.0

    _ALLOWED_KEYS = {
        "database_url", "events_dir", "faces_dir", "known_faces_dir", "unknown_faces_dir",
        "save_events", "save_event_images", "event_cooldown_seconds",
    }

    @property
    def directories(self) -> tuple[Path, ...]:
        return (self.events_dir, self.faces_dir, self.known_faces_dir, self.unknown_faces_dir)

    def ensure_directories(self) -> None:
        """Létrehozza a hiányzó mentési mappákat."""
        for directory in self.directories:
            directory.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_dict(cls, data: dict[str, Any], base_dir: Path) -> "StorageConfig":
        _reject_unknown(data, cls._ALLOWED_KEYS, "storage")
        defaults = cls()
        faces_dir = _resolve_path(data.get("faces_dir", defaults.faces_dir), base_dir)
        database_url = str(data.get("database_url", defaults.database_url)).strip()
        if not database_url:
            raise ConfigError("storage.database_url nem lehet üres (pl. 'sqlite:///data/app.db').")
        database_url = _resolve_sqlite_url(database_url, base_dir)

        return cls(
            database_url=database_url,
            events_dir=_resolve_path(data.get("events_dir", defaults.events_dir), base_dir),
            faces_dir=faces_dir,
            known_faces_dir=_resolve_path(data.get("known_faces_dir", faces_dir / "known"), base_dir),
            unknown_faces_dir=_resolve_path(
                data.get("unknown_faces_dir", faces_dir / "unknown"), base_dir
            ),
            save_events=bool(data.get("save_events", defaults.save_events)),
            save_event_images=bool(data.get("save_event_images", defaults.save_event_images)),
            event_cooldown_seconds=_positive_number(
                data, "event_cooldown_seconds", defaults.event_cooldown_seconds, "storage"
            ),
        )


# ---------------------------------------------------------------------------
# Teljes konfiguráció
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class AppConfig:
    """A betöltött teljes konfiguráció."""

    name: str
    log_level: str
    log_file: Path | None
    log_max_bytes: int
    log_backup_count: int
    capture: CaptureConfig
    web: WebConfig
    detection: DetectionConfig
    faces: FaceConfig
    storage: StorageConfig
    cameras: list[CameraConfig] = field(default_factory=list)
    config_path: Path | None = None

    def enabled_cameras(self) -> list[CameraConfig]:
        return [camera for camera in self.cameras if camera.enabled]

    def get_camera(self, name: str) -> CameraConfig:
        for camera in self.cameras:
            if camera.name == name:
                return camera
        known = ", ".join(camera.name for camera in self.cameras) or "(nincs)"
        raise ConfigError(f"Ismeretlen kamera: '{name}'. Elérhető kamerák: {known}")


def _load_dotenv(path: Path) -> None:
    """``.env`` betöltése, ha elérhető a python-dotenv; egyébként egyszerű parser."""
    if not path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(path, override=False)
        return
    except ImportError:
        pass

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _check_duplicate_names(cameras: Iterable[CameraConfig]) -> None:
    seen: set[str] = set()
    for camera in cameras:
        if camera.name in seen:
            raise ConfigError(f"Duplikált kameranév a konfigurációban: '{camera.name}'")
        seen.add(camera.name)


def load_config(
    config_path: str | Path = "config.yaml",
    env_path: str | Path | None = ".env",
) -> AppConfig:
    """Betölti és validálja a konfigurációt.

    :param config_path: a YAML konfiguráció útvonala
    :param env_path: a ``.env`` fájl útvonala (``None`` = ne töltsük be)
    :raises ConfigError: hiányzó fájl, hibás érték vagy hiányzó env változó esetén
    """
    config_path = Path(config_path).expanduser()
    if not config_path.exists():
        raise ConfigError(
            f"A konfigurációs fájl nem található: {config_path}. "
            "A projekt gyökerében lévő config.yaml sablonból indulj ki, "
            "vagy add meg a --config kapcsolóval a helyes útvonalat."
        )

    if env_path is not None:
        _load_dotenv(Path(env_path).expanduser())

    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"A {config_path} tartalmának YAML objektumnak kell lennie.")

    data = _expand_tree(raw)
    base_dir = config_path.resolve().parent

    app_section = _section(data, "app")
    log_level = str(app_section.get("log_level", "INFO")).upper()
    if log_level not in _LOG_LEVELS:
        raise ConfigError(
            f"Érvénytelen app.log_level: {log_level}. Lehetséges értékek: {', '.join(_LOG_LEVELS)}"
        )

    log_file_raw = app_section.get("log_file")
    log_file = _resolve_path(log_file_raw, base_dir) if log_file_raw else None

    cameras_section = data.get("cameras")
    if not isinstance(cameras_section, list) or not cameras_section:
        raise ConfigError("A 'cameras' szekcióban legalább egy kamerát meg kell adni.")
    cameras = [CameraConfig.from_dict(item, idx) for idx, item in enumerate(cameras_section)]
    _check_duplicate_names(cameras)

    return AppConfig(
        name=str(app_section.get("name", "camera-facedetect")),
        log_level=log_level,
        log_file=log_file,
        log_max_bytes=int(app_section.get("log_max_bytes", 5_000_000)),
        log_backup_count=int(app_section.get("log_backup_count", 3)),
        capture=CaptureConfig.from_dict(_section(data, "capture")),
        web=WebConfig.from_dict(_section(data, "web")),
        detection=DetectionConfig.from_dict(_section(data, "detection")),
        faces=FaceConfig.from_dict(_section(data, "faces"), base_dir),
        storage=StorageConfig.from_dict(_section(data, "storage"), base_dir),
        cameras=cameras,
        config_path=config_path,
    )
