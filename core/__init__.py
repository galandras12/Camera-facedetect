"""Alap szolgáltatások: konfiguráció betöltés és naplózás."""

from core.config import (
    AppConfig,
    CameraConfig,
    CaptureConfig,
    ConfigError,
    DetectionConfig,
    FaceConfig,
    StorageConfig,
    WebConfig,
    load_config,
)
from core.logging_setup import get_logger, setup_logging

__all__ = [
    "AppConfig",
    "CameraConfig",
    "CaptureConfig",
    "ConfigError",
    "DetectionConfig",
    "FaceConfig",
    "StorageConfig",
    "WebConfig",
    "load_config",
    "get_logger",
    "setup_logging",
]
