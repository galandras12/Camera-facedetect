"""Kamerastream kezelés.

Felelősség: az RTSP streamek megnyitása, olvasása kameránként külön szálon,
újracsatlakozás hiba esetén, és a legfrissebb képkockák megosztása a webes
(és később a felismerési) réteggel a ``FrameStore``-on keresztül.
"""

from capture.camera import CameraStream, Frame, StreamStats
from capture.frame_store import FrameStore
from capture.manager import CameraManager

__all__ = ["CameraManager", "CameraStream", "Frame", "FrameStore", "StreamStats"]
