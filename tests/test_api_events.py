"""Az eseménynapló webes végpontjainak tesztjei."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

pytest.importorskip("cv2")
pytest.importorskip("httpx")

import cv2  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from storage.models import Event, FaceEvent  # noqa: E402
from web.api import create_router  # noqa: E402

NOW = datetime(2026, 8, 21, 12, 0, 0)


@pytest.fixture
def seeded(database, storage_config):
    """Néhány esemény és arc, hogy legyen mit szűrni."""
    image_path = storage_config.events_dir / "bejarat" / "2026-08-21" / "120000_person.jpg"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(image_path), np.full((64, 64, 3), 120, dtype=np.uint8))

    face_path = storage_config.unknown_faces_dir / "20260821-120000_bejarat.jpg"
    face_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(face_path), np.full((32, 32, 3), 200, dtype=np.uint8))

    with database.session() as session:
        first = Event(
            camera_id="bejarat",
            object_type="person",
            confidence=0.91,
            timestamp=NOW,
            image_path=str(image_path),
        )
        first.faces.append(
            FaceEvent(person_name="Anna", similarity=0.83, image_path=str(face_path))
        )
        session.add(first)
        session.add(
            Event(
                camera_id="udvar",
                object_type="dog",
                confidence=0.55,
                timestamp=NOW - timedelta(days=1),
            )
        )
        session.add(
            Event(
                camera_id="bejarat",
                object_type="car",
                confidence=0.72,
                timestamp=NOW - timedelta(days=3),
            )
        )
    return storage_config


@pytest.fixture
def client(database, seeded, storage_config):
    app = FastAPI()
    app.include_router(create_router(database, storage_config))
    with TestClient(app) as test_client:
        yield test_client


class TestListEvents:
    def test_newest_first(self, client):
        body = client.get("/api/events").json()

        assert body["total"] == 3
        assert [item["object_type"] for item in body["items"]] == ["person", "dog", "car"]
        assert body["items"][0]["face_count"] == 1

    def test_filter_by_camera(self, client):
        body = client.get("/api/events", params={"camera": "udvar"}).json()

        assert body["total"] == 1
        assert body["items"][0]["camera_id"] == "udvar"

    def test_filter_by_type(self, client):
        body = client.get("/api/events", params={"type": "car"}).json()

        assert [item["object_type"] for item in body["items"]] == ["car"]

    def test_filter_by_person(self, client):
        body = client.get("/api/events", params={"person": "Anna"}).json()

        assert body["total"] == 1
        assert body["items"][0]["object_type"] == "person"

    def test_filter_by_date_range(self, client):
        body = client.get(
            "/api/events", params={"from": "2026-08-20", "to": "2026-08-21"}
        ).json()

        assert [item["object_type"] for item in body["items"]] == ["person", "dog"]

    def test_to_date_covers_the_whole_day(self, client):
        """A 'to=2026-08-21' a nap végéig értendő, nem éjfélig."""
        body = client.get("/api/events", params={"to": "2026-08-21"}).json()

        assert body["total"] == 3

    def test_invalid_date_is_rejected(self, client):
        response = client.get("/api/events", params={"from": "tegnap"})

        assert response.status_code == 400
        assert "Érvénytelen dátum" in response.json()["detail"]

    def test_pagination(self, client):
        first = client.get("/api/events", params={"page": 1, "per_page": 2}).json()
        second = client.get("/api/events", params={"page": 2, "per_page": 2}).json()

        assert len(first["items"]) == 2
        assert len(second["items"]) == 1
        assert first["pages"] == 2
        assert first["items"][0]["id"] != second["items"][0]["id"]

    def test_page_size_is_capped(self, client):
        assert client.get("/api/events", params={"per_page": 5000}).status_code == 422

    def test_empty_result_is_valid(self, client):
        body = client.get("/api/events", params={"camera": "nincs"}).json()

        assert body["items"] == []
        assert body["total"] == 0
        assert body["pages"] == 0


class TestEventDetails:
    def test_details_include_faces(self, client):
        event_id = client.get("/api/events").json()["items"][0]["id"]

        body = client.get(f"/api/events/{event_id}").json()

        assert body["object_type"] == "person"
        assert body["faces"][0]["person_name"] == "Anna"
        assert body["faces"][0]["is_known"] is True
        assert body["faces"][0]["image_url"].endswith("/image")

    def test_unknown_event_is_404(self, client):
        response = client.get("/api/events/9999")

        assert response.status_code == 404
        assert "Nincs ilyen esemény" in response.json()["detail"]


class TestImages:
    def test_event_image_is_served(self, client):
        event_id = client.get("/api/events").json()["items"][0]["id"]

        response = client.get(f"/api/events/{event_id}/image")

        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"
        assert len(response.content) > 100

    def test_face_image_is_served(self, client):
        event_id = client.get("/api/events").json()["items"][0]["id"]
        face_id = client.get(f"/api/events/{event_id}").json()["faces"][0]["id"]

        response = client.get(f"/api/faces/{face_id}/image")

        assert response.status_code == 200
        assert response.headers["content-type"] == "image/jpeg"

    def test_event_without_an_image_is_404(self, client):
        events = client.get("/api/events", params={"camera": "udvar"}).json()["items"]

        response = client.get(f"/api/events/{events[0]['id']}/image")

        assert response.status_code == 404

    def test_missing_file_is_404(self, client, database, seeded):
        from sqlalchemy import select

        event_id = client.get("/api/events").json()["items"][0]["id"]
        with database.session() as session:
            event = session.get(Event, event_id)
            from pathlib import Path

            Path(event.image_path).unlink()

        assert client.get(f"/api/events/{event_id}/image").status_code == 404

    def test_paths_outside_the_storage_dirs_are_refused(self, client, database):
        """Csak a mentési mappákból szolgálunk ki fájlt."""
        event_id = client.get("/api/events").json()["items"][0]["id"]
        with database.session() as session:
            session.get(Event, event_id).image_path = "/etc/passwd"

        response = client.get(f"/api/events/{event_id}/image")

        assert response.status_code == 403


class TestSummary:
    def test_summary_counts(self, client):
        body = client.get("/api/events/summary").json()

        assert body["total"] == 3
        assert body["by_camera"] == {"bejarat": 2, "udvar": 1}
        assert body["by_type"] == {"person": 1, "dog": 1, "car": 1}
        assert body["by_person"] == {"Anna": 1}
        assert body["latest"]["object_type"] == "person"


# ---------------------------------------------------------------------------
# Statisztikák és szűrő értékek (7. fázis)
# ---------------------------------------------------------------------------
class TestStats:
    @pytest.fixture
    def client_with_cameras(self, database, seeded, storage_config):
        """Kliens, ami a kamerák állapotát is ismeri."""
        app = FastAPI()
        app.include_router(
            create_router(
                database,
                storage_config,
                camera_status=lambda: {"active": 1, "total": 2, "names": ["bejarat", "udvar"]},
            )
        )
        with TestClient(app) as test_client:
            yield test_client

    def test_camera_counts_come_from_the_web_layer(self, client_with_cameras):
        body = client_with_cameras.get("/api/stats").json()

        assert body["cameras_active"] == 1
        assert body["cameras_total"] == 2

    def test_today_and_last_24_hours_are_counted(self, database, storage_config):
        """A mai eseményeket és a 24 órán belüli ismeretlen arcokat számoljuk."""
        now = datetime.now()
        with database.session() as session:
            fresh = Event(camera_id="bejarat", object_type="person", timestamp=now)
            fresh.faces.append(FaceEvent(person_name="unknown", similarity=0.1))
            fresh.faces.append(FaceEvent(person_name="Anna", similarity=0.9))
            session.add(fresh)

            old = Event(
                camera_id="bejarat", object_type="person", timestamp=now - timedelta(days=3)
            )
            old.faces.append(FaceEvent(person_name="unknown", similarity=0.1))
            session.add(old)

        app = FastAPI()
        app.include_router(create_router(database, storage_config))
        with TestClient(app) as client:
            body = client.get("/api/stats").json()

        assert body["events_today"] == 1
        assert body["unknown_faces_24h"] == 1, "a 3 napos ismeretlen arc nem számít bele"
        assert body["known_people_24h"] == 1
        assert body["last_unknown"]["camera_id"] == "bejarat"

    def test_empty_database_gives_zeros(self, database, storage_config):
        app = FastAPI()
        app.include_router(create_router(database, storage_config))
        with TestClient(app) as client:
            body = client.get("/api/stats").json()

        assert body["events_today"] == 0
        assert body["unknown_faces_24h"] == 0
        assert body["last_unknown"] is None


class TestFilterOptions:
    def test_values_come_from_the_events(self, client):
        body = client.get("/api/filters").json()

        assert body["cameras"] == ["bejarat", "udvar"]
        assert body["types"] == ["car", "dog", "person"]
        assert body["people"] == ["Anna"], "az 'unknown' nem személynév"

    def test_configured_cameras_are_included(self, database, seeded, storage_config):
        """Egy még eseménnyel nem rendelkező kamera is választható legyen."""
        app = FastAPI()
        app.include_router(
            create_router(
                database, storage_config, camera_status=lambda: {"names": ["uj_kamera"]}
            )
        )
        with TestClient(app) as client:
            body = client.get("/api/filters").json()

        assert "uj_kamera" in body["cameras"]
