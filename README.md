# Speech to Text (Hindi + English, real-time)

Flask + MySQL web app. Speak into the mic; words appear live (interim results in grey, final in black).
Save transcripts to MySQL and manage them (Create / Read / Update / Delete) in the dashboard.
Export the complete transcription history as a UTF-8 CSV file from the dashboard.

## Live deployment
[Open the app](https://textrcog.onrender.com)

## Stack
- Backend: Python, Flask, Flask-SQLAlchemy, PyMySQL, Gunicorn
- Database: MySQL (utf8mb4 so Devanagari is stored correctly)
- Frontend: HTML/CSS/JS with the browser Web Speech API (Chrome / Edge)

## Run locally
```bash
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
mysql -u root -p < schema.sql                      # creates DB + table (tables also auto-create)
cp .env.example .env                               # edit DATABASE_URL
python app.py                                      # http://localhost:5000
```

## API
| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/transcriptions?q= | list / search |
| POST | /api/transcriptions | create `{text, language}` |
| GET | /api/transcriptions/:id | read one |
| PUT | /api/transcriptions/:id | update |
| DELETE | /api/transcriptions/:id | delete |

## Deploy (Render + Aiven MySQL, both have free tiers)
1. Create a free MySQL service on Aiven; copy host, port, user, password, db name.
2. Push this repo to GitHub.
3. On Render: New → Web Service → connect repo.
   Build: `pip install -r requirements.txt`  Start: `gunicorn app:app`
4. Add env var `DATABASE_URL=mysql+pymysql://USER:PASS@HOST:PORT/DB?charset=utf8mb4`
   (Aiven needs SSL: append `&ssl_ca=/etc/ssl/certs/ca-certificates.crt`).
5. Open the Render URL (HTTPS is required for microphone access).

## Notes
- Choose `hi-IN` for Hindi with English words mixed in; `en-IN` for Hinglish in Roman script.
- Speech recognition runs in the browser (Chrome sends audio to Google's service), so it needs an internet connection.
