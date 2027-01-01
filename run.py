"""Start Relay: python run.py"""
import os
import secrets
from pathlib import Path

import uvicorn

os.chdir(Path(__file__).resolve().parent)
env = Path(".env")
if not env.exists():
    env.write_text(f"SECRET_KEY={secrets.token_hex(32)}\n")

uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
