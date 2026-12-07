"""Database settings for the API, Alembic and the demo loader."""

import os

from sqlalchemy.engine import URL, make_url


def database_url() -> URL:
    value = os.environ.get("DATABASE_URL")
    if not value:
        raise RuntimeError("Установите DATABASE_URL. Пример подключения есть в README.")
    url = make_url(value)
    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername="postgresql+psycopg")
    if url.drivername != "postgresql+psycopg":
        raise RuntimeError("Требуется PostgreSQL с драйвером psycopg.")
    return url
