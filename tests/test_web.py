"""A FastAPI végpontok tesztjei (valódi kamera nélkül, generált videóból)."""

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


def camera_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name.startswith("camera-")]


@pytest.fixture
def client(app_config):
    """Elindított alkalmazás - a lifespan indítja a kamerákat is."""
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


class TestIndexPage:
    def test_every_camera_gets_a_tile(self, client):
        response = client.get("/")

        assert response.status_code == 200
        assert 'src="/stream/teszt"' in response.text
        assert 'src="/stream/teszt2"' in response.text
        assert response.text.count('class="tile"') == 2

    def test_tiles_are_labelled_with_camera_names(self, client):
        text = client.get("/").text

        assert '<span class="tile__name">teszt</span>' in text
        assert '<span class="tile__name">teszt2</span>' in text
        assert "Masodik kamera" in text

    def test_grid_layout_is_used(self, client):
        assert 'class="grid"' in client.get("/").text
        assert "grid-template-columns" in client.get("/static/style.css").text


class TestStreamEndpoint:
    @pytest.mark.parametrize("camera_id", ["teszt", "teszt2"])
    def test_stream_returns_mjpeg(self, live_server, camera_id):
        """Végtelen MJPEG folyam: valódi szerverrel teszteljük, pár képkockát olvasva.

        (A FastAPI TestClient nem tud lekapcsolódni egy soha véget nem érő
        válaszról, ezért indul itt igazi uvicorn szerver.)
        """
        with httpx.stream("GET", f"{live_server}/stream/{camera_id}", timeout=20) as response:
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

    def test_two_streams_can_run_at_the_same_time(self, live_server):
        """Két csempe egyszerre nyitva - ezt csinálja a böngésző is."""
        first = httpx.stream("GET", f"{live_server}/stream/teszt", timeout=20)
        second = httpx.stream("GET", f"{live_server}/stream/teszt2", timeout=20)
        with first as response_a, second as response_b:
            for response in (response_a, response_b):
                payload = b""
                for chunk in response.iter_bytes():
                    payload += chunk
                    if payload.count(b"--frame") >= 1:
                        break
                assert JPEG_MAGIC in payload

    def test_unknown_camera_returns_404(self, client):
        response = client.get("/stream/nincs_ilyen")

        assert response.status_code == 404
        detail = response.json()["detail"]
        assert "teszt" in detail and "teszt2" in detail


class TestHealth:
    def test_health_lists_every_camera(self, client):
        body = client.get("/health").json()

        assert body["cameras_total"] == 2
        assert [item["camera"] for item in body["cameras"]] == ["teszt", "teszt2"]
        assert all(item["running"] for item in body["cameras"])

    def test_health_reports_connection_state(self, client):
        deadline = time.time() + 15
        while time.time() < deadline:
            body = client.get("/health").json()
            if body["cameras_connected"] == 2:
                break
            time.sleep(0.2)

        assert body["status"] == "ok"
        assert body["cameras_connected"] == 2
        assert all(item["frames_received"] > 0 for item in body["cameras"])

    def test_passwords_are_never_exposed(self, app_config):
        secret = CameraConfig(
            name="titkos",
            rtsp_url="rtsp://admin:szupertitkos@10.0.0.1:554/stream1",
            description="Titkos",
        )
        config = type(app_config)(**{**vars(app_config), "cameras": [secret]})

        with TestClient(create_app(config)) as client:
            assert "szupertitkos" not in client.get("/health").text
            assert "szupertitkos" not in client.get("/").text


class TestLifecycle:
    def test_cameras_stop_when_the_server_stops(self, app_config):
        """Graceful shutdown: a szerver leállása után nem marad kameraszál."""
        before = len(camera_threads())

        with TestClient(create_app(app_config)) as client:
            client.get("/health")
            assert len(camera_threads()) >= before + 2

        deadline = time.time() + 10
        while time.time() < deadline and len(camera_threads()) > before:
            time.sleep(0.1)
        assert len(camera_threads()) == before

    def test_config_without_enabled_cameras_is_rejected(self, app_config):
        disabled = CameraConfig(name="a", rtsp_url="rtsp://10.0.0.1:554/stream1", enabled=False)
        config = type(app_config)(**{**vars(app_config), "cameras": [disabled]})

        with pytest.raises(ConfigError, match="Egyetlen engedélyezett kamera sincs"):
            create_app(config)
