"""Konfiguráció betöltése YAML fájlból, környezeti változó feloldással.

A projektben nincs hardcode-olt beállítás: minden érték a config.yaml-ből jön,
a titkok (kamera felhasználónév/jelszó) pedig ``${VAR}`` hivatkozásokon
keresztül a környezetből (.env) oldódnak fel.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote

import yaml

# ${VAR} vagy ${VAR:-alapertelmezes}
_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")

_VALID_TRANSPORTS = ("tcp", "udp")


class ConfigError(Exception):
    """Hibás vagy hiányos konfiguráció."""


def _expand_env(value: str, *, where: str) -> str:
    """``${VAR}`` hivatkozások feloldása egy string értékben."""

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


def _require(section: dict[str, Any], key: str, where: str) -> Any:
    if key not in section:
        raise ConfigError(f"Hiányzó kötelező kulcs: {where}.{key}")
    return section[key]


@dataclass(frozen=True)
class CameraConfig:
    """Egy kamera beállításai."""

    name: str
    enabled: bool = True
    host: str | None = None
    port: int = 554
    stream_path: str = "/stream1"
    username: str | None = None
    password: str | None = None
    url: str | None = None
    source: str | int | None = None
    resize_width: int | None = None
    target_fps: float | None = None

    @property
    def display_name(self) -> str:
        return self.name.replace("_", " ").title()

    def build_source(self) -> str | int:
        """A cv2.VideoCapture-nek átadható forrás.

        Prioritás: ``source`` (teszt: fájl vagy webkamera index) > ``url`` >
        ``host`` alapján összeállított RTSP URL.
        """
        if self.source is not None:
            return self.source
        if self.url:
            return self.url
        if not self.host:
            raise ConfigError(
                f"A(z) '{self.name}' kamerához meg kell adni a 'host', 'url' "
                "vagy 'source' mezők valamelyikét."
            )
        credentials = ""
        if self.username:
            credentials = quote(self.username, safe="")
            if self.password:
                credentials += f":{quote(self.password, safe='')}"
            credentials += "@"
        path = self.stream_path if self.stream_path.startswith("/") else f"/{self.stream_path}"
        return f"rtsp://{credentials}{self.host}:{self.port}{path}"

    def safe_source(self) -> str:
        """Naplózásra alkalmas forrás: a jelszó kimaszkolva."""
        source = self.build_source()
        if not isinstance(source, str):
            return str(source)
        return re.sub(r"(rtsp://[^:/@]+:)[^@]*(@)", r"\1***\2", source)

    @classmethod
    def from_dict(cls, data: dict[str, Any], index: int) -> "CameraConfig":
        where = f"cameras[{index}]"
        if not isinstance(data, dict):
            raise ConfigError(f"{where}: kamera bejegyzésnek objektumnak kell lennie.")
        name = str(_require(data, "name", where)).strip()
        if not name:
            raise ConfigError(f"{where}.name nem lehet üres.")

        unknown = set(data) - {
            "name", "enabled", "host", "port", "stream_path", "username",
            "password", "url", "source", "resize_width", "target_fps",
        }
        if unknown:
            raise ConfigError(f"{where}: ismeretlen kulcs(ok): {', '.join(sorted(unknown))}")

        source = data.get("source")
        if isinstance(source, str) and source.isdigit():
            source = int(source)

        resize_width = data.get("resize_width")
        if resize_width is not None:
            resize_width = int(resize_width)
            if resize_width <= 0:
                raise ConfigError(f"{where}.resize_width pozitív egész legyen.")

        target_fps = data.get("target_fps")
        if target_fps is not None:
            target_fps = float(target_fps)
            if target_fps <= 0:
                raise ConfigError(f"{where}.target_fps pozitív szám legyen.")

        return cls(
            name=name,
            enabled=bool(data.get("enabled", True)),
            host=data.get("host"),
            port=int(data.get("port", 554)),
            stream_path=str(data.get("stream_path", "/stream1")),
            username=data.get("username"),
            password=data.get("password"),
            url=data.get("url"),
            source=source,
            resize_width=resize_width,
            target_fps=target_fps,
        )


@dataclass(frozen=True)
class CaptureConfig:
    """A stream olvasás globális beállításai."""

    target_fps: float = 10.0
    rtsp_transport: str = "tcp"
    open_timeout_seconds: float = 10.0
    read_timeout_seconds: float = 15.0
    reconnect_delay_seconds: float = 3.0
    max_reconnect_delay_seconds: float = 60.0
    stats_interval_seconds: float = 10.0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CaptureConfig":
        defaults = cls()
        transport = str(data.get("rtsp_transport", defaults.rtsp_transport)).lower()
        if transport not in _VALID_TRANSPORTS:
            raise ConfigError(
                f"capture.rtsp_transport értéke {_VALID_TRANSPORTS} egyike lehet, kapott: {transport}"
            )
        values: dict[str, Any] = {"rtsp_transport": transport}
        for key in (
            "target_fps", "open_timeout_seconds", "read_timeout_seconds",
            "reconnect_delay_seconds", "max_reconnect_delay_seconds",
            "stats_interval_seconds",
        ):
            raw = data.get(key, getattr(defaults, key))
            number = float(raw)
            if number <= 0:
                raise ConfigError(f"capture.{key} pozitív szám legyen, kapott: {raw}")
            values[key] = number
        if values["max_reconnect_delay_seconds"] < values["reconnect_delay_seconds"]:
            raise ConfigError(
                "capture.max_reconnect_delay_seconds nem lehet kisebb, mint "
                "capture.reconnect_delay_seconds."
            )
        return cls(**values)


@dataclass(frozen=True)
class PathsConfig:
    """Adatkönyvtárak (a későbbi fázisok ide mentenek)."""

    faces_dir: Path = Path("faces")
    events_dir: Path = Path("events")
    snapshots_dir: Path = Path("snapshots")

    def ensure(self) -> None:
        for path in (self.faces_dir, self.events_dir, self.snapshots_dir):
            path.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_dict(cls, data: dict[str, Any], base_dir: Path) -> "PathsConfig":
        defaults = cls()

        def resolve(key: str) -> Path:
            raw = Path(str(data.get(key, getattr(defaults, key))))
            return raw if raw.is_absolute() else (base_dir / raw)

        return cls(
            faces_dir=resolve("faces_dir"),
            events_dir=resolve("events_dir"),
            snapshots_dir=resolve("snapshots_dir"),
        )


@dataclass(frozen=True)
class AppConfig:
    """A betöltött teljes konfiguráció."""

    name: str
    log_level: str
    log_file: Path | None
    capture: CaptureConfig
    paths: PathsConfig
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
    """.env betöltése, ha elérhető a python-dotenv; egyébként egyszerű parser."""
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
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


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
    """Betölti és validálja a konfigurációt."""
    config_path = Path(config_path).expanduser()
    if not config_path.exists():
        raise ConfigError(
            f"A konfigurációs fájl nem található: {config_path}. "
            "Másold le a config.example.yaml fájlt config.yaml néven."
        )

    if env_path is not None:
        _load_dotenv(Path(env_path).expanduser())

    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"A {config_path} tartalmának YAML objektumnak kell lennie.")

    data = _expand_tree(raw)
    base_dir = config_path.resolve().parent

    app_section = data.get("app") or {}
    if not isinstance(app_section, dict):
        raise ConfigError("Az 'app' szekciónak objektumnak kell lennie.")

    log_file_raw = app_section.get("log_file")
    log_file: Path | None = None
    if log_file_raw:
        candidate = Path(str(log_file_raw))
        log_file = candidate if candidate.is_absolute() else base_dir / candidate

    capture_section = data.get("capture") or {}
    if not isinstance(capture_section, dict):
        raise ConfigError("A 'capture' szekciónak objektumnak kell lennie.")

    paths_section = data.get("paths") or {}
    if not isinstance(paths_section, dict):
        raise ConfigError("A 'paths' szekciónak objektumnak kell lennie.")

    cameras_section = data.get("cameras")
    if not isinstance(cameras_section, list) or not cameras_section:
        raise ConfigError("A 'cameras' szekcióban legalább egy kamerát meg kell adni.")

    cameras = [CameraConfig.from_dict(item, idx) for idx, item in enumerate(cameras_section)]
    _check_duplicate_names(cameras)

    log_level = str(app_section.get("log_level", "INFO")).upper()
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ConfigError(f"Érvénytelen app.log_level: {log_level}")

    return AppConfig(
        name=str(app_section.get("name", "camera-facedetect")),
        log_level=log_level,
        log_file=log_file,
        capture=CaptureConfig.from_dict(capture_section),
        paths=PathsConfig.from_dict(paths_section, base_dir),
        cameras=cameras,
        config_path=config_path,
    )
