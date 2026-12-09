import os

os.environ["DATABASE_URL"] = "sqlite://"
from app import app
from app import db


def test_crud_and_search():
    with app.app_context():
        db.drop_all()
        db.create_all()
    client = app.test_client()
    created = client.post(
        "/api/transcriptions",
        json={"text": "नमस्ते from India", "language": "hi-IN"},
    )
    assert created.status_code == 201
    item = created.get_json()

    listed = client.get("/api/transcriptions?q=India")
    assert listed.status_code == 200
    assert len(listed.get_json()) == 1
    assert listed.get_json()[0]["id"] == item["id"]

    updated = client.put(
        f"/api/transcriptions/{item['id']}",
        json={"text": "Namaste from India", "language": "en-IN"},
    )
    assert updated.status_code == 200
    assert updated.get_json()["text"] == "Namaste from India"

    deleted = client.delete(f"/api/transcriptions/{item['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/transcriptions/{item['id']}").status_code == 404


def test_health_and_original_speech_recognition_ui():
    client = app.test_client()
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}

    page = client.get("/")
    assert page.status_code == 200
    assert b'id="start"' in page.data
    assert b"Web Speech API" in page.data

    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert b"window.SpeechRecognition || window.webkitSpeechRecognition" in script.data


def test_history_can_be_filtered_by_language():
    with app.app_context():
        db.drop_all()
        db.create_all()
    client = app.test_client()
    client.post("/api/transcriptions", json={"text": "नमस्ते", "language": "hi-IN"})
    client.post("/api/transcriptions", json={"text": "Hello", "language": "en-IN"})

    response = client.get("/api/transcriptions?language=hi-IN")
    page = client.get("/")

    assert response.status_code == 200
    assert [item["language"] for item in response.get_json()] == ["hi-IN"]
    assert b'id="languageFilter"' in page.data
    assert b'$("languageFilter").addEventListener("change", loadHistory)' in (
        client.get("/static/app.js").data
    )
