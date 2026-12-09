import csv
import io
import os
from datetime import datetime

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request
from flask_sqlalchemy import SQLAlchemy

load_dotenv()

app = Flask(__name__)

# MySQL via PyMySQL, e.g. mysql+pymysql://user:pass@host:3306/dbname?charset=utf8mb4
# Falls back to SQLite only for quick local smoke tests.
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///local.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 280}
app.config["JSON_AS_ASCII"] = False  # keep Devanagari readable in JSON

db = SQLAlchemy(app)


class Transcription(db.Model):
    __tablename__ = "transcriptions"

    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.Text, nullable=False)
    language = db.Column(db.String(16), nullable=False, default="hi-IN")
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    def to_dict(self):
        return {
            "id": self.id,
            "text": self.text,
            "language": self.language,
            "created_at": self.created_at.isoformat() + "Z",
            "updated_at": self.updated_at.isoformat() + "Z",
        }


with app.app_context():
    db.create_all()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/health")
def health():
    return {"status": "ok"}


# ---------- CRUD API ----------
@app.get("/api/transcriptions")
def list_transcriptions():
    q = request.args.get("q", "").strip()
    query = Transcription.query
    if q:
        query = query.filter(Transcription.text.like(f"%{q}%"))
    items = query.order_by(Transcription.created_at.desc()).limit(500).all()
    return jsonify([t.to_dict() for t in items])


@app.get("/api/transcriptions/export.csv")
def export_transcriptions():
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["id", "text", "language", "created_at", "updated_at"])
    items = Transcription.query.order_by(Transcription.created_at.desc()).all()
    for item in items:
        writer.writerow(
            [
                item.id,
                item.text,
                item.language,
                item.created_at.isoformat() + "Z",
                item.updated_at.isoformat() + "Z",
            ]
        )
    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=transcriptions.csv"},
    )


@app.post("/api/transcriptions")
def create_transcription():
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "text is required"}), 400
    t = Transcription(text=text, language=data.get("language") or "hi-IN")
    db.session.add(t)
    db.session.commit()
    return jsonify(t.to_dict()), 201


@app.get("/api/transcriptions/<int:tid>")
def get_transcription(tid):
    return jsonify(Transcription.query.get_or_404(tid).to_dict())


@app.put("/api/transcriptions/<int:tid>")
def update_transcription(tid):
    t = Transcription.query.get_or_404(tid)
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "text is required"}), 400
    t.text = text
    if data.get("language"):
        t.language = data["language"]
    db.session.commit()
    return jsonify(t.to_dict())


@app.delete("/api/transcriptions/<int:tid>")
def delete_transcription(tid):
    t = Transcription.query.get_or_404(tid)
    db.session.delete(t)
    db.session.commit()
    return "", 204


if __name__ == "__main__":
    app.run(debug=True, port=int(os.getenv("PORT", 5000)))
