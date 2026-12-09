import os
import tempfile

import pytest

from app import app
from models import db


@pytest.fixture()
def client():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.unlink(path)
    app.config.update(
        TESTING=True,
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{path}",
    )
    with app.app_context():
        db.drop_all()
        db.create_all()
    with app.test_client() as test_client:
        yield test_client
    if os.path.exists(path):
        os.unlink(path)


def test_crud_and_search(client):
    created = client.post(
        "/api/transcriptions",
        json={"text": "नमस्ते from India", "language": "hi", "duration": 12.5},
    )
    assert created.status_code == 201
    item = created.get_json()
    assert item["duration"] == 12.5

    listed = client.get("/api/transcriptions?q=India")
    assert listed.status_code == 200
    payload = listed.get_json()
    assert payload["total"] == 1
    assert payload["items"][0]["id"] == item["id"]

    updated = client.put(
        f"/api/transcriptions/{item['id']}",
        json={"text": "Namaste from India", "language": "auto", "duration": 15},
    )
    assert updated.status_code == 200
    assert updated.get_json()["text"] == "Namaste from India"

    deleted = client.delete(f"/api/transcriptions/{item['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/transcriptions/{item['id']}").status_code == 404


def test_create_validation_and_stats(client):
    assert client.post("/api/transcriptions", json={"text": "  "}).status_code == 400
    assert client.post(
        "/api/transcriptions",
        json={"text": "Hello world", "duration": "not-a-number"},
    ).status_code == 400

    client.post(
        "/api/transcriptions",
        json={"text": "Hello world", "language": "en", "duration": 8},
    )
    stats = client.get("/api/dashboard/stats")
    assert stats.status_code == 200
    data = stats.get_json()
    assert data["total"] == 1
    assert data["duration"] == 8
    assert data["languages"][0]["language"] == "en"


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json()["speech_engine"] == "faster-whisper"
