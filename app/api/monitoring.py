"""Audit trail, notifications, telemetry and production reports."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import PositiveInt

from app.api.common import Pagination, Reader, Result, Store, Writer
from app.api.schemas import TelemetryInput
from app.database import entity, insert, rows
from app.services import telemetry
from app.services.audit import list_events
from app.services.reports import REPORTS
from app.services.validation import require

router = APIRouter(tags=["Мониторинг"])


@router.get("/events")
def events(
    db: Store, identity: Reader, page: Pagination, batch: PositiveInt | None = None
) -> Result:
    return page.result(list_events(db, batch))


@router.get("/notifications")
def notifications(db: Store, identity: Reader, page: Pagination) -> Result:
    data = rows(
        db,
        """SELECT n.id, n.read_at, e.action, e.detail, e.batch_id, e.created
           FROM notifications n JOIN events e ON e.id=n.event_id
           WHERE n.user_id=%s ORDER BY n.id DESC""",
        (identity.actor,),
    )
    return page.result(data)


@router.post("/notifications/{key}/read")
def read_notification(key: PositiveInt, ctx: Writer) -> Result:
    result = ctx.db.execute(
        """UPDATE notifications SET read_at=COALESCE(read_at, CURRENT_TIMESTAMP)
           WHERE id=%s AND user_id=%s RETURNING id""",
        (key, ctx.actor),
    )
    require(result.fetchone(), "Уведомление не найдено.", 404)
    return ctx.done({"id": key})


@router.get("/telemetry")
def equipment_telemetry(
    db: Store, identity: Reader, page: Pagination, batch: PositiveInt | None = None
) -> Result:
    return page.result(telemetry.latest_readings(db, batch))


@router.post("/telemetry", status_code=201)
def record_telemetry(payload: TelemetryInput, ctx: Writer) -> Result:
    ctx.allow("technologist", "admin")
    equipment = entity(ctx.db, "equipment", payload.equipment_id)
    if payload.batch_id is not None:
        batch = entity(ctx.db, "batches", payload.batch_id)
        require(
            batch["line"] == equipment["line"],
            "Оборудование и партия должны быть на одной линии.",
        )
    return ctx.done({"id": insert(ctx.db, "telemetry", payload.as_data())})


@router.get("/reports/{name}")
def report(
    name: Literal["batches", "deviations", "recipes", "firing", "blocks"],
    db: Store,
    identity: Reader,
    page: Pagination,
    start: Annotated[date, Query(alias="from")] = date(2000, 1, 1),
    end: Annotated[date | None, Query(alias="to")] = None,
) -> Result:
    identity.allow("technologist", "manager", "admin")
    end = end or date.today()
    require(start <= end, "Начало периода должно предшествовать окончанию.")
    return page.result(rows(db, REPORTS[name], (start, end)))
