"""Database settings for the API, Alembic and the demo loader."""

import os
from pathlib import Path

from sqlalchemy.engine import URL, make_url

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def setting(name: str) -> str | None:
    """Read an environment variable or a KEY=VALUE entry in the project .env."""
    value = os.environ.get(name)
    if value is not None:
        return value

    try:
        lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return None

    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if separator and key.strip() == name:
            value = value.strip()
            if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
                return value[1:-1]
            return value
    return None


def database_url() -> URL:
    value = setting("DATABASE_URL")
    if not value:
        raise RuntimeError("Укажите DATABASE_URL в .env или в переменных окружения.")
    url = make_url(value)
    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername="postgresql+psycopg")
    if url.drivername != "postgresql+psycopg":
        raise RuntimeError("Требуется PostgreSQL с драйвером psycopg.")
    return url
