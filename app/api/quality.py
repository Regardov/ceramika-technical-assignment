"""Laboratory queues, measurements, decisions and protocols."""

from typing import Literal

from fastapi import APIRouter
from pydantic import PositiveInt

from app.api.common import Pagination, Reader, Result, Store, Writer
from app.api.schemas import LabDecision, LabKind, LabTestInput, Measurements
from app.services import laboratory

router = APIRouter(prefix="/lab", tags=["Лаборатория"])
LAB_READ = ("lab", "technologist", "manager", "admin")


@router.get("/queue/{kind}")
def queue(kind: LabKind, db: Store, identity: Reader, page: Pagination) -> Result:
    identity.allow(*LAB_READ)
    return page.result(laboratory.lab_queue(db, kind))


@router.get("/specs/{kind}")
def specifications(
    kind: LabKind, db: Store, identity: Reader, page: Pagination
) -> Result:
    identity.allow(*LAB_READ)
    return page.result(laboratory.specifications(db, kind))


@router.get("/targets/{kind}/{key}")
def target(kind: LabKind, key: PositiveInt, db: Store, identity: Reader) -> Result:
    identity.allow(*LAB_READ)
    return Result(data=laboratory.target_detail(db, kind, key))


@router.get("/protocols")
def list_protocols(db: Store, identity: Reader, page: Pagination) -> Result:
    identity.allow(*LAB_READ)
    return page.result(laboratory.protocols(db))


@router.get("/tests/{key}")
def get_test(key: PositiveInt, db: Store, identity: Reader) -> Result:
    identity.allow(*LAB_READ)
    return Result(data=laboratory.test_detail(db, key))


@router.post("/tests", status_code=201)
def create_test(payload: LabTestInput, ctx: Writer) -> Result:
    ctx.allow("lab")
    return ctx.done(laboratory.create_test(ctx.db, payload.as_data(), ctx.actor))


@router.post("/tests/{key}/decide")
def decide_test(key: PositiveInt, payload: LabDecision, ctx: Writer) -> Result:
    ctx.allow("lab")
    return ctx.done(
        laboratory.lab_action(ctx.db, key, "decide", payload.as_data(), ctx.actor)
    )


@router.post("/tests/{key}/{action}")
def measure_test(
    key: PositiveInt,
    action: Literal["save", "finish"],
    payload: Measurements,
    ctx: Writer,
) -> Result:
    ctx.allow("lab")
    return ctx.done(
        laboratory.lab_action(ctx.db, key, action, payload.as_data(), ctx.actor)
    )
