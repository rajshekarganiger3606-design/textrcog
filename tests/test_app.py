import csv
import io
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


def test_history_csv_export_preserves_unicode_and_escapes_fields():
    with app.app_context():
        db.drop_all()
        db.create_all()
    client = app.test_client()
    client.post(
        "/api/transcriptions",
        json={"text": 'नमस्ते, "world"', "language": "hi-IN"},
    )

    response = client.get("/api/transcriptions/export.csv")
    rows = list(csv.reader(io.StringIO(response.data.decode("utf-8-sig"))))

    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert response.headers["Content-Disposition"] == (
        "attachment; filename=transcriptions.csv"
    )
    assert rows[0] == ["id", "text", "language", "created_at", "updated_at"]
    assert rows[1][1:3] == ['नमस्ते, "world"', "hi-IN"]
    assert response.data.startswith(b"\xef\xbb\xbf")
