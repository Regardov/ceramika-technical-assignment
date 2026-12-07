"""Database sessions and record access shared by the services."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import update as sql_update
from sqlalchemy.engine import MappingResult
from sqlmodel import Session

from app.models import TABLE_MODELS
from app.services.validation import require

WRITE_LOCK = 781_265_149


class Database:
    """Use one SQLAlchemy transaction for ORM writes and PostgreSQL queries."""

    def __init__(self, session: Session):
        self.session = session

    def execute(self, sql: str, args: tuple | list = ()) -> MappingResult | None:
        # Services use bound psycopg parameters in their SQL joins and reports.
        result = self.session.connection().exec_driver_sql(sql, tuple(args))
        return result.mappings() if result.returns_rows else None


def lock_writes(db: Database) -> None:
    db.execute("SELECT pg_advisory_xact_lock(%s)", (WRITE_LOCK,))


def json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def json_row(record):
    if record is None:
        return None
    return {key: json_value(value) for key, value in record.items()}


def rows(db: Database, sql: str, args: tuple | list = ()) -> list[dict]:
    return [json_row(row) for row in db.execute(sql, args).fetchall()]


def one(db: Database, sql: str, args: tuple | list = ()) -> dict | None:
    return json_row(db.execute(sql, args).fetchone())


def entity(db: Database, table: str, key: int) -> dict:
    model = TABLE_MODELS[table]
    record = db.session.get(model, key, populate_existing=True)
    require(record is not None, "Запись не найдена.", 404)
    return {
        column.name: json_value(getattr(record, column.name))
        for column in model.__table__.columns
    }


def typed_fields(model, fields: dict) -> dict:
    values = {}
    for name, value in fields.items():
        target = model.__table__.columns[name].type.python_type
        if isinstance(value, str) and target in (date, datetime):
            value = target.fromisoformat(value)
        values[name] = value
    return values


def insert(db: Database, table: str, data: dict) -> int | None:
    model = TABLE_MODELS[table]
    record = model(**typed_fields(model, data))
    db.session.add(record)
    db.session.flush()
    return getattr(record, "id", None)


def update(db: Database, table: str, key: int, data: dict) -> None:
    if data:
        model = TABLE_MODELS[table]
        statement = (
            sql_update(model).where(model.id == key).values(typed_fields(model, data))
        )
        db.session.execute(statement)
