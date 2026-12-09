# VoxScript - Multilingual Real-Time Speech-to-Text

A production-oriented Flask application for live English, Hindi, and Hinglish transcription using a self-hosted Faster-Whisper model. Browser audio is streamed over Socket.IO, processed in short chunks, and displayed progressively while each completed transcript is stored in SQLAlchemy.

## Features

- Self-hosted Faster-Whisper transcription
- English, Hindi, and automatic language detection
- MediaRecorder audio capture with pause/resume
- WebSocket chunk processing and overlap de-duplication
- Recording timer, processing status, copy, clear, and save controls
- Searchable, paginated transcription history
- View, edit, delete, copy, and TXT download actions
- Dashboard totals, duration, language statistics, and recent activity
- Light and dark themes
- SQLite local fallback and MySQL cloud support

## Technology

| Area | Technology |
|---|---|
| Backend | Python, Flask |
| Real-time | Flask-SocketIO, Socket.IO |
| Speech AI | Faster-Whisper, OpenAI Whisper multilingual model |
| Database | SQLAlchemy, SQLite, MySQL with PyMySQL |
| Frontend | HTML5, CSS3, JavaScript, MediaRecorder, Web Audio |
| Production server | Gunicorn threaded worker + Socket.IO threading mode |

## Architecture

```text
Browser MediaRecorder
        |
        | 4-second audio chunks over Socket.IO
        v
Flask-SocketIO endpoint
        |
        v
WhisperService singleton
        |
        v
Faster-Whisper model (one process-wide instance)
        |
        v
Confirmed text + detected language
        |
        v
SQLAlchemy / SQLite or MySQL
```

## Local setup

Requirements: Python 3.10-3.12, FFmpeg support supplied by PyAV, and a modern browser.

```powershell
cd speech-to-text
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python app.py
```

Open `http://localhost:5000`. Microphone access works on localhost or HTTPS.

For MySQL:

```text
DATABASE_URL=mysql+pymysql://USER:PASSWORD@HOST:3306/speech_to_text?charset=utf8mb4
```

Then create the schema:

```bash
mysql -u USER -p < schema.sql
```

Flask also calls `db.create_all()` at startup.

## Whisper configuration

The model is loaded once and reused by the process.

| Variable | Default | Description |
|---|---|---|
| `WHISPER_MODEL` | `small` | Faster-Whisper model size |
| `WHISPER_DEVICE` | `cpu` | `cpu` or `cuda` |
| `WHISPER_COMPUTE_TYPE` | `int8` | CPU quantization; use `float16` for compatible GPU |
| `DATABASE_URL` | SQLite local database | SQLAlchemy database URL |
| `CORS_ALLOWED_ORIGINS` | `*` | Comma-separated Socket.IO origins |

First recognition downloads the selected model unless it is already cached. CPU inference needs enough RAM; the `small` model is substantially heavier than a browser-only recognizer.

## REST API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/transcriptions?q=&page=&per_page=` | Paginated list/search |
| POST | `/api/transcriptions` | Create `{text, language, duration}` |
| GET | `/api/transcriptions/<id>` | Retrieve one |
| PUT | `/api/transcriptions/<id>` | Update `{text, language, duration}` |
| DELETE | `/api/transcriptions/<id>` | Delete |
| GET | `/api/dashboard/stats` | Totals, durations, recent items, languages |

Health check: `GET /health`

## WebSocket events

| Event | Direction | Data |
|---|---|---|
| `audio_chunk` | Browser -> server | `{language, audio}` as binary ArrayBuffer |
| `processing` | Server -> browser | Chunk processing state |
| `transcription` | Server -> browser | Segment, cumulative text, and detected language |
| `transcription_error` | Server -> browser | Recognition or validation error |
| `recording_state` | Browser -> server | Start or stop state and duration |

## Tests

```bash
pip install pytest
pytest -q
```

Tests cover CRUD operations, validation, search, pagination, and dashboard statistics. Real multilingual accuracy and microphone permission behavior require hardware/audio samples and are not simulated with fake results.

## Deployment

1. Push the project to GitHub.
2. Create a Web Service with Python.
3. Set `WHISPER_MODEL`, `WHISPER_DEVICE`, `WHISPER_COMPUTE_TYPE`, `DATABASE_URL`, and `SECRET_KEY`.
4. Use the included Procfile:

```text
web: gunicorn --worker-class gthread --workers 1 --threads 100 app:app
```

5. Serve over HTTPS. Microphone access and MediaRecorder recording require a secure origin.

Faster-Whisper is CPU/RAM intensive. Small free-tier instances may not start or may run out of memory. For reliable CPU speech recognition, use at least 2 GB RAM and consider a dedicated GPU or larger instance. A browser-only speech API is intentionally not used as a fallback because it does not meet the self-hosted requirement.

## Known limitations

- The first model load can take time.
- Network interruption stops real-time delivery until Socket.IO reconnects.
- Streaming accuracy improves with longer, overlap-free chunks; this version uses 4-second browser chunks.
- Long continuous recordings should remain under the configured 1-hour save limit.
