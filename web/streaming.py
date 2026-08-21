"""MJPEG stream előállítása egy kamera képkockáiból.

A ``multipart/x-mixed-replace`` válasz egymás után küldi a JPEG képeket,
így egy sima ``<img>`` tag is meg tudja jeleníteni az élő képet, külön
JavaScript nélkül.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, AsyncIterator, Callable

import cv2
import numpy as np

from capture import CameraStream
from core.config import WebConfig

logger = logging.getLogger(__name__)

BOUNDARY = "frame"
MEDIA_TYPE = f"multipart/x-mixed-replace; boundary={BOUNDARY}"

# Ennyi ideig várunk új képkockára, mielőtt "nincs kapcsolat" képet küldünk.
_OFFLINE_AFTER_SECONDS = 2.0
_PLACEHOLDER_SIZE = (640, 360)  # szélesség, magasság


def encode_jpeg(image: Any, quality: int) -> bytes | None:
    """Egy képkockát JPEG bájtokká alakít."""
    ok, buffer = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return None
    return buffer.tobytes()


def placeholder_image(lines: list[str]) -> Any:
    """Sötét szürke kép a megadott szövegsorokkal.

    Az OpenCV beépített betűkészlete nem tartalmaz ékezetes betűket, ezért
    ide szándékosan ékezet nélküli szöveg kerül.
    """
    width, height = _PLACEHOLDER_SIZE
    image = np.full((height, width, 3), 32, dtype=np.uint8)
    start_y = height // 2 - (len(lines) - 1) * 18
    for index, text in enumerate(lines):
        (text_width, _), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
        cv2.putText(
            image,
            text,
            (max(10, (width - text_width) // 2), start_y + index * 36),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (220, 220, 220),
            2,
            cv2.LINE_AA,
        )
    return image


def multipart_chunk(jpeg: bytes) -> bytes:
    """Egy képkocka a multipart válaszhoz tartozó fejlécekkel."""
    return (
        f"--{BOUNDARY}\r\n"
        f"Content-Type: image/jpeg\r\n"
        f"Content-Length: {len(jpeg)}\r\n\r\n"
    ).encode("ascii") + jpeg + b"\r\n"


def _render(image: Any, overlay: "Callable[[Any], Any] | None", quality: int) -> bytes | None:
    """Ráfesti a rátétet (ha van), majd JPEG-be kódol - külön szálban futtatva."""
    if overlay is not None:
        image = overlay(image)
    return encode_jpeg(image, quality)


async def mjpeg_frames(
    stream: CameraStream,
    config: WebConfig,
    overlay: "Callable[[Any], Any] | None" = None,
    max_frames: int | None = None,
) -> AsyncIterator[bytes]:
    """Végtelen MJPEG folyam a kamera legfrissebb képkockáiból.

    :param stream: a futó kamerastream
    :param config: webes beállítások (FPS, JPEG minőség)
    :param overlay: opcionális képátalakítás kódolás előtt (pl. a felismerési
        keretek kirajzolása); az eredeti képkockát nem módosíthatja
    :param max_frames: teszteléshez: ennyi képkocka után leáll
    """
    interval = 1.0 / config.stream_fps if config.stream_fps > 0 else 0.0
    sent = 0
    last_index = -1
    last_frame_at = time.time()

    try:
        while max_frames is None or sent < max_frames:
            frame = stream.read()

            if frame is not None and frame.index != last_index:
                last_index = frame.index
                last_frame_at = time.time()
                jpeg = await asyncio.to_thread(
                    _render, frame.image, overlay, config.jpeg_quality
                )
                if jpeg is None:
                    logger.warning("[%s] A képkocka JPEG kódolása sikertelen.", stream.name)
                    await asyncio.sleep(interval)
                    continue
            elif time.time() - last_frame_at > _OFFLINE_AFTER_SECONDS:
                error = stream.stats.last_error or "nincs kapcsolat"
                jpeg = await asyncio.to_thread(
                    encode_jpeg,
                    placeholder_image([stream.name.upper(), "NINCS KEP", error_to_ascii(error)]),
                    config.jpeg_quality,
                )
                if jpeg is None:
                    await asyncio.sleep(interval)
                    continue
            else:
                # Van kapcsolat, csak még nincs új kép: várunk a következőre.
                await asyncio.sleep(min(interval, 0.05) or 0.05)
                continue

            yield multipart_chunk(jpeg)
            sent += 1
            if interval:
                await asyncio.sleep(interval)
    except asyncio.CancelledError:  # a böngésző bezárta a kapcsolatot
        logger.debug("[%s] Az MJPEG kapcsolat lezárult.", stream.name)
        raise


def error_to_ascii(text: str) -> str:
    """Ékezetek eltávolítása az OpenCV feliratokhoz."""
    table = str.maketrans("áéíóöőúüűÁÉÍÓÖŐÚÜŰ", "aeiooouuuAEIOOOUUU")
    return text.translate(table).upper()
