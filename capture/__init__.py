"""Kamerastream kezelés (RTSP olvasás, újracsatlakozás, több kamera)."""

from capture.camera import (
    CameraStream,
    Frame,
    StreamStats,
    configure_ffmpeg_options,
    grab_single_frame,
    open_capture,
)
from capture.manager import CameraManager

__all__ = [
    "CameraManager",
    "CameraStream",
    "Frame",
    "StreamStats",
    "configure_ffmpeg_options",
    "grab_single_frame",
    "open_capture",
]
