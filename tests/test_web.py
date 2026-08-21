"""A FastAPI végpontok tesztjei (TestClient-tel, valódi kamera nélkül)."""

from __future__ import annotations

import socket
import threading
import time

import pytest

pytest.importorskip("cv2")
httpx = pytest.importorskip("httpx")

import uvicorn  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from core.config import CameraConfig, ConfigError  # noqa: E402
from web import create_app  # noqa: E402

JPEG_MAGIC = b"\xff\xd8\xff"


@pytest.fixture
def client(app_config):
    """Elindított alkalmazás - a lifespan indítja a kamerastreamet is."""
    with TestClient(create_app(app_config)) as test_client:
        yield test_client


@pytest.fixture
def live_server(app_config):
    """Valódi uvicorn szerver szabad porton, a teszt idejére."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    server = uvicorn.Server(
        uvicorn.Config(
            create_app(app_config), host="127.0.0.1", port=port, log_config=None, log_level="warning"
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    if not server.started:
        server.should_exit = True
        pytest.fail("A teszt szerver nem indult el időben.")

    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=15)


def test_index_page_shows_the_stream(client, app_config):
    response = client.get("/")

    assert response.status_code == 200
    assert 'src="/stream/teszt"' in response.text
    assert app_config.name in response.text


def test_stylesheet_is_served(client):
    response = client.get("/static/style.css")

    assert response.status_code == 200
    assert "camera__image" in response.text


def test_stream_endpoint_returns_mjpeg(live_server):
    """Végtelen MJPEG folyam: valódi szerverrel teszteljük, néhány képkockát olvasva.

    (A FastAPI TestClient nem tud lekapcsolódni egy soha véget nem érő
    válaszról, ezért indul itt igazi uvicorn szerver.)
    """
    with httpx.stream("GET", f"{live_server}/stream/teszt", timeout=15) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("multipart/x-mixed-replace")

        payload = b""
        for chunk in response.iter_bytes():
            payload += chunk
            if payload.count(b"--frame") >= 2:
                break

    assert payload.startswith(b"--frame\r\n")
    assert b"Content-Type: image/jpeg" in payload
    assert JPEG_MAGIC in payload


def test_index_page_is_served_by_real_server(live_server):
    response = httpx.get(f"{live_server}/", timeout=10)

    assert response.status_code == 200
    assert 'src="/stream/teszt"' in response.text


def test_unknown_camera_returns_404(client):
    response = client.get("/stream/nincs_ilyen")

    assert response.status_code == 404
    assert "config.yaml" in response.json()["detail"]


def test_health_reports_stream_state(client):
    response = client.get("/health")
    body = response.json()

    assert response.status_code == 200
    assert body["camera"] == "teszt"
    assert body["running"] is True
    assert body["status"] in {"ok", "disconnected"}
    assert "frames_received" in body


def test_health_hides_password(app_config):
    """A jelszó a JSON válaszba sem kerülhet bele."""
    secret_camera = CameraConfig(
        name="teszt",
        rtsp_url="rtsp://admin:szupertitkos@10.0.0.1:554/stream1",
        description="Titkos",
    )
    config = type(app_config)(**{**vars(app_config), "cameras": [secret_camera]})

    with TestClient(create_app(config)) as client:
        assert "szupertitkos" not in client.get("/health").text
        assert "szupertitkos" not in client.get("/").text


def test_disabled_first_camera_is_rejected(app_config):
    disabled = CameraConfig(name="teszt", rtsp_url="rtsp://10.0.0.1:554/stream1", enabled=False)
    config = type(app_config)(**{**vars(app_config), "cameras": [disabled]})

    with pytest.raises(ConfigError, match="ki van kapcsolva"):
        create_app(config)
