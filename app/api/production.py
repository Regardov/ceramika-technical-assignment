"""Production batches, shop-floor execution and incidents."""

from typing import Literal

from fastapi import APIRouter
from pydantic import PositiveInt

from app.api.common import Pagination, Reader, Result, Store, Writer
from app.api.schemas import (
    BatchInput,
    BatchProgramInput,
    BatchRawInput,
    IncidentInput,
    IncidentResolution,
    Measurements,
)
from app.database import entity
from app.services import catalog, production
from app.services.audit import audit
from app.services.validation import require

router = APIRouter(tags=["Производство"])
TECH = ("technologist", "admin")


@router.get("/batches")
def list_batches(
    db: Store, identity: Reader, page: Pagination, active: bool = False
) -> Result:
    return page.result(production.list_batches(db, active))


@router.get("/batches/{key}")
def get_batch(key: PositiveInt, db: Store, identity: Reader) -> Result:
    return Result(data=production.batch_detail(db, key))


@router.post("/batches", status_code=201)
def create_batch(payload: BatchInput, ctx: Writer) -> Result:
    ctx.allow(*TECH)
    return ctx.done(production.create_batch(ctx.db, payload.as_data(), ctx.actor))


@router.post("/batches/{key}/launch")
def launch_batch(key: PositiveInt, ctx: Writer) -> Result:
    ctx.allow(*TECH)
    return ctx.done(production.launch_batch(ctx.db, key, ctx.actor))


def ensure_planned(key, ctx):
    ctx.allow(*TECH)
    status = entity(ctx.db, "batches", key)["status"]
    require(status == "planned", "Состав можно менять до запуска партии.")


def save_composition(key, ctx):
    audit(
        ctx.db, ctx.actor, "Обновлена комплектация партии", "batches", key, batch_id=key
    )
    return ctx.done(production.batch_detail(ctx.db, key))


@router.post("/batches/{key}/raw")
def attach_raw_lot(key: PositiveInt, payload: BatchRawInput, ctx: Writer) -> Result:
    ensure_planned(key, ctx)
    production.add_raw(ctx.db, key, payload.as_data())
    return save_composition(key, ctx)


@router.post("/batches/{key}/program")
def attach_program(key: PositiveInt, payload: BatchProgramInput, ctx: Writer) -> Result:
    ensure_planned(key, ctx)
    production.add_program(ctx.db, key, payload.program_id)
    return save_composition(key, ctx)


@router.post("/batches/{batch_id}/steps/{execution_id}/{action}")
def change_step(
    batch_id: PositiveInt,
    execution_id: PositiveInt,
    action: Literal["start", "save", "finish", "skip"],
    ctx: Writer,
    payload: Measurements | None = None,
) -> Result:
    ctx.allow("operator")
    fields = payload.as_data() if payload else {}
    return ctx.done(
        production.run_step(ctx.db, batch_id, execution_id, action, fields, ctx.actor)
    )


@router.post("/batches/{key}/incident", status_code=201)
def report_incident(key: PositiveInt, payload: IncidentInput, ctx: Writer) -> Result:
    ctx.allow("operator", "technologist")
    return ctx.done(
        production.create_incident(ctx.db, key, payload.as_data(), ctx.actor)
    )


@router.get("/incidents")
def list_incidents(db: Store, identity: Reader, page: Pagination) -> Result:
    return page.result(catalog.catalog_list(db, "incidents"))


@router.get("/incidents/{key}")
def get_incident(key: PositiveInt, db: Store, identity: Reader) -> Result:
    return Result(data=catalog.catalog_detail(db, "incidents", key))


@router.post("/incidents/{key}/resolve")
def resolve_incident(
    key: PositiveInt, payload: IncidentResolution, ctx: Writer
) -> Result:
    ctx.allow(*TECH)
    return ctx.done(
        production.resolve_incident(ctx.db, key, payload.as_data(), ctx.actor)
    )
