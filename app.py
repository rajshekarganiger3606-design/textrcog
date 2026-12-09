import os

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from flask_socketio import SocketIO
from sqlalchemy import func

from config import Config
from models import db, Transcription
from speech.whisper_service import get_whisper_service


load_dotenv()

app = Flask(__name__)
app.config.from_object(Config)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "development-only-change-me")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

db.init_app(app)

socketio = SocketIO(
    app,
    cors_allowed_origins=os.getenv("CORS_ALLOWED_ORIGINS", "*").split(","),
    async_mode=os.getenv("SOCKETIO_ASYNC_MODE", "threading"),
    max_http_buffer_size=8 * 1024 * 1024,
)

recording_sessions = {}


def _deduplicate_overlap(previous, new_text):
    if not previous or not new_text:
        return new_text
    previous_words = previous.lower().split()
    new_words = new_text.split()
    max_overlap = min(len(previous_words), len(new_words), 12)
    for size in range(max_overlap, 0, -1):
        if previous_words[-size:] == [word.lower() for word in new_words[:size]]:
            return " ".join(new_words[size:])
    return new_text


with app.app_context():
    db.create_all()

    # Upgrade an existing SQLite database created by an earlier starter version.
    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite"):
        import sqlite3
        uri = app.config["SQLALCHEMY_DATABASE_URI"]
        path = uri.removeprefix("sqlite:///")
        if not path.startswith((":", "/")):
            instance_path = os.path.join(app.instance_path, path)
            if os.path.exists(instance_path):
                path = instance_path
        if os.path.exists(path):
            conn = sqlite3.connect(path)
            try:
                columns = {row[1] for row in conn.execute("PRAGMA table_info(transcriptions)").fetchall()}
                if "duration" not in columns:
                    conn.execute("ALTER TABLE transcriptions ADD COLUMN duration FLOAT NOT NULL DEFAULT 0")
                    conn.commit()
            finally:
                conn.close()


@app.route("/")
@app.route("/dashboard")
def dashboard():
    return render_template("index.html")


@app.route("/transcription")
@app.route("/history")
@app.route("/settings")
def app_page():
    return render_template("index.html")


@app.route("/health")
def health():
    return {"status": "ok", "speech_engine": "faster-whisper"}


@app.get("/api/transcriptions")
def list_transcriptions():
    q = request.args.get("q", "").strip()
    page = max(request.args.get("page", default=1, type=int), 1)
    per_page = min(max(request.args.get("per_page", default=20, type=int), 1), 100)

    query = Transcription.query
    if q:
        query = query.filter(Transcription.text.ilike(f"%{q}%"))
    pagination = query.order_by(Transcription.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    return jsonify({
        "items": [item.to_dict() for item in pagination.items],
        "page": pagination.page,
        "pages": pagination.pages,
        "total": pagination.total,
    })


@app.post("/api/transcriptions")
def create_transcription():
    data = request.get_json(silent=True) or {}
    text = str(data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "text is required"}), 400
    if len(text) > 100_000:
        return jsonify({"error": "text exceeds the 100,000 character limit"}), 400

    language = str(data.get("language") or "auto").strip()[:20]
    duration = data.get("duration", 0)
    try:
        duration = max(0.0, min(float(duration), 3600.0))
    except (TypeError, ValueError):
        return jsonify({"error": "duration must be a number"}), 400

    item = Transcription(text=text, language=language, duration=duration)
    db.session.add(item)
    db.session.commit()
    return jsonify(item.to_dict()), 201


@app.get("/api/transcriptions/<int:tid>")
def get_transcription(tid):
    item = db.session.get(Transcription, tid)
    if item is None:
        return jsonify({"error": "transcription not found"}), 404
    return jsonify(item.to_dict())


@app.put("/api/transcriptions/<int:tid>")
def update_transcription(tid):
    item = db.session.get(Transcription, tid)
    if item is None:
        return jsonify({"error": "transcription not found"}), 404
    data = request.get_json(silent=True) or {}
    text = str(data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "text is required"}), 400
    if len(text) > 100_000:
        return jsonify({"error": "text exceeds the 100,000 character limit"}), 400

    item.text = text
    if data.get("language"):
        item.language = str(data["language"]).strip()[:20]
    if "duration" in data:
        try:
            item.duration = max(0.0, min(float(data["duration"]), 3600.0))
        except (TypeError, ValueError):
            return jsonify({"error": "duration must be a number"}), 400
    db.session.commit()
    return jsonify(item.to_dict())


@app.delete("/api/transcriptions/<int:tid>")
def delete_transcription(tid):
    item = db.session.get(Transcription, tid)
    if item is None:
        return jsonify({"error": "transcription not found"}), 404
    db.session.delete(item)
    db.session.commit()
    return "", 204


@app.get("/api/dashboard/stats")
def dashboard_stats():
    total = db.session.query(func.count(Transcription.id)).scalar() or 0
    duration = db.session.query(func.coalesce(func.sum(Transcription.duration), 0)).scalar() or 0
    recent = Transcription.query.order_by(Transcription.created_at.desc()).limit(5).all()

    language_rows = (
        db.session.query(Transcription.language, func.count(Transcription.id))
        .group_by(Transcription.language)
        .order_by(func.count(Transcription.id).desc())
        .all()
    )
    return jsonify({
        "total": total,
        "duration": float(duration),
        "recent": [item.to_dict() for item in recent],
        "languages": [{"language": language or "unknown", "count": count} for language, count in language_rows],
    })


@socketio.on("connect")
def handle_connect():
    recording_sessions[request.sid] = {
        "confirmed": "",
        "language": "auto",
        "duration": 0.0,
        "chunks": 0,
    }
    return True


@socketio.on("disconnect")
def handle_disconnect():
    recording_sessions.pop(request.sid, None)


@socketio.on("audio_chunk")
def handle_audio_chunk(payload):
    session = recording_sessions.setdefault(request.sid, {
        "confirmed": "",
        "language": "auto",
        "duration": 0.0,
        "chunks": 0,
    })

    try:
        if isinstance(payload, dict):
            language = payload.get("language", "auto")
            audio = payload.get("audio")
        else:
            language = "auto"
            audio = payload

        if not audio:
            socketio.emit("transcription_error", {"error": "Empty audio chunk"}, to=request.sid)
            return
        if not isinstance(audio, (bytes, bytearray)):
            socketio.emit("transcription_error", {"error": "Audio must be binary data"}, to=request.sid)
            return

        session["chunks"] += 1
        socketio.emit("processing", {"status": "processing"}, to=request.sid)
        result = get_whisper_service().transcribe(bytes(audio), language)

        segment = _deduplicate_overlap(session["confirmed"], result["text"])
        if segment:
            separator = " " if session["confirmed"] else ""
            session["confirmed"] += separator + segment

        detected = result["language"]
        if language != "auto":
            detected = language
        session["language"] = detected

        socketio.emit("transcription", {
            "text": segment,
            "confirmed": session["confirmed"],
            "language": detected,
            "language_probability": result["language_probability"],
        }, to=request.sid)
    except (ValueError, RuntimeError) as exc:
        socketio.emit("transcription_error", {"error": str(exc)}, to=request.sid)


@socketio.on("recording_state")
def handle_recording_state(payload):
    session = recording_sessions.setdefault(request.sid, {
        "confirmed": "",
        "language": "auto",
        "duration": 0.0,
        "chunks": 0,
    })
    state = payload.get("state") if isinstance(payload, dict) else None
    duration = payload.get("duration", 0) if isinstance(payload, dict) else 0
    if state == "stop":
        try:
            session["duration"] = max(0.0, float(duration))
        except (TypeError, ValueError):
            session["duration"] = 0.0
    if state == "start":
        session["confirmed"] = ""
        session["chunks"] = 0
        session["duration"] = 0.0


if __name__ == "__main__":
    socketio.run(app, debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", 5000)))
