"""Az MJPEG folyam előállításának tesztjei."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import pytest

pytest.importorskip("cv2")

import numpy as np  # noqa: E402

from capture.camera import Frame, StreamStats  # noqa: E402
from core.config import WebConfig  # noqa: E402
from web.streaming import (  # noqa: E402
    BOUNDARY,
    encode_jpeg,
    error_to_ascii,
    mjpeg_frames,
    multipart_chunk,
    placeholder_image,
)

JPEG_MAGIC = b"\xff\xd8\xff"


@dataclass
class FakeStream:
    """Minimális CameraStream helyettesítő a folyam teszteléséhez."""

    frame: Frame | None = None
    name: str = "teszt"
    stats: StreamStats = StreamStats()

    def read(self) -> Frame | None:
        return self.frame


def make_frame(index: int = 1, value: int = 120) -> Frame:
    image = np.full((48, 64, 3), value, dtype=np.uint8)
    return Frame(camera_name="teszt", image=image, timestamp=time.time(), index=index)


def collect(stream, config: WebConfig, count: int) -> list[bytes]:
    async def run() -> list[bytes]:
        return [chunk async for chunk in mjpeg_frames(stream, config, max_frames=count)]

    return asyncio.run(run())


def test_encode_jpeg_produces_jpeg_bytes():
    jpeg = encode_jpeg(make_frame().image, quality=70)

    assert jpeg is not None
    assert jpeg.startswith(JPEG_MAGIC)


def test_lower_quality_gives_smaller_image():
    image = np.random.randint(0, 255, (240, 320, 3), dtype=np.uint8)

    assert len(encode_jpeg(image, 20)) < len(encode_jpeg(image, 95))


def test_multipart_chunk_has_boundary_and_headers():
    chunk = multipart_chunk(b"1234")

    assert chunk.startswith(f"--{BOUNDARY}\r\n".encode())
    assert b"Content-Type: image/jpeg" in chunk
    assert b"Content-Length: 4" in chunk
    assert chunk.endswith(b"1234\r\n")


def test_placeholder_image_has_expected_shape():
    image = placeholder_image(["TESZT", "NINCS KEP"])

    assert image.shape == (360, 640, 3)


def test_error_to_ascii_removes_accents():
    assert error_to_ascii("Időtúllépés") == "IDOTULLEPES"


def test_stream_sends_frames_as_they_arrive():
    config = WebConfig(stream_fps=50, jpeg_quality=60)
    chunks = collect(FakeStream(frame=make_frame()), config, count=3)

    assert len(chunks) == 3
    for chunk in chunks:
        assert chunk.startswith(f"--{BOUNDARY}\r\n".encode())
        assert JPEG_MAGIC in chunk


def test_offline_placeholder_is_sent_when_no_frame_arrives():
    """Kép nélkül a néző "nincs kép" táblát kap, nem üres oldalt."""
    config = WebConfig(stream_fps=50, jpeg_quality=60)
    stream = FakeStream(frame=None, stats=StreamStats(last_error="A stream megnyitása sikertelen"))

    started = time.time()
    chunks = collect(stream, config, count=1)

    assert len(chunks) == 1
    assert JPEG_MAGIC in chunks[0]
    # a "nincs kép" tábla csak rövid várakozás után jelenik meg
    assert time.time() - started >= 1.0
