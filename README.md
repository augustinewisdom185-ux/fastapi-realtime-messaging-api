# Relay

A one-to-one messaging app: a FastAPI backend that also serves its own web interface.

## Features

- Sign up and sign in (bcrypt password hashing, JWT)
- Find people by username
- Live messages over WebSockets, with read status
- Rate limiting on sign-up, sign-in and sending

## Run locally

    python -m venv venv
    source venv/bin/activate      # Windows: venv\\Scripts\\activate
    pip install -r requirements.txt
    python run.py

Open http://127.0.0.1:8000. API docs are at `/docs`. To chat with yourself, sign in as a second user in a private window.

## Tests

    pytest

## Configuration

| Variable | Purpose | Default |
| --- | --- | --- |
| `SECRET_KEY` | Signs login tokens, 32+ characters (required) | none; `run.py` creates one locally |
| `DATABASE_URL` | SQLite or PostgreSQL URL | `sqlite:///./message.db` |
| `ORIGIN` | Comma-separated origins for separate frontends | local addresses |
| `ACCESS_TOKEN_EXPIRATION` | Login lifetime in minutes | `30` |

## Deploy on Render

1. Push this repository to GitHub.
2. In Render, choose **New > Postgres**. Copy its **Internal Database URL**.
3. Choose **New > Web Service** and connect the repository. Use the same region as the database.
4. Set:
   - Language: `Python 3`
   - Build command: `pip install -r requirements.txt`
   - Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"`
   - Health check path: `/health`
5. Add environment variables `DATABASE_URL` (from step 2) and `SECRET_KEY` (output of `python -c "import secrets; print(secrets.token_hex(32))"`).
6. Deploy, then open your `onrender.com` address.

Pushing to the connected branch redeploys automatically.

## Limitations

- Run a single instance: live delivery and rate limits are held in memory.
- Tables are created at startup. Changing existing columns needs a migration (for example with Alembic).
- On Render's free plan the service sleeps after 15 idle minutes, and the free database expires after 30 days.
