"""CRUD routes for shared catalogs and administrative records."""

from fastapi import APIRouter
from pydantic import PositiveInt

from app.api.common import Pagination, Reader, Result, Store, Writer
from app.api.schemas import (
    DepartmentInput,
    EquipmentInput,
    MaterialInput,
    OrderInput,
    ProductInput,
    ProgramInput,
    RawLotInput,
    RoleInput,
    UserInput,
)
from app.database import rows
from app.services import catalog

router = APIRouter(tags=["Справочники"])


def register_catalog(group, payload_type, write_roles, *, read_roles=()):
    """Expose the same CRUD semantics for each catalog with its own input schema."""
    path = f"/{group}"

    @router.get(path, name=f"list_{group}")
    def list_items(db: Store, identity: Reader, page: Pagination) -> Result:
        if read_roles:
            identity.allow(*read_roles)
        return page.result(catalog.catalog_list(db, group))

    @router.get(path + "/{key}", name=f"get_{group}")
    def get_item(key: PositiveInt, db: Store, identity: Reader) -> Result:
        if read_roles:
            identity.allow(*read_roles)
        return Result(data=catalog.catalog_detail(db, group, key))

    def store_item(ctx, key, payload):
        ctx.allow(*write_roles)
        fields = payload.model_dump(mode="json")
        if group == "users":
            return catalog.write_user(ctx.db, key, fields, ctx.actor)
        return catalog.write_catalog(ctx.db, group, key, fields, ctx.actor)

    @router.post(path, name=f"create_{group}", status_code=201)
    def create_item(payload: payload_type, ctx: Writer) -> Result:
        return ctx.done(store_item(ctx, None, payload))

    @router.put(path + "/{key}", name=f"replace_{group}")
    def replace_item(key: PositiveInt, payload: payload_type, ctx: Writer) -> Result:
        return ctx.done(store_item(ctx, key, payload))

    @router.delete(path + "/{key}", name=f"delete_{group}")
    def delete_item(key: PositiveInt, ctx: Writer) -> Result:
        ctx.allow(*write_roles)
        if group == "users":
            return ctx.done(catalog.delete_user(ctx.db, key, ctx.actor))
        return ctx.done(catalog.delete_catalog(ctx.db, group, key, ctx.actor))


TECH = ("technologist", "admin")
ADMIN = ("admin",)
register_catalog("products", ProductInput, TECH)
register_catalog("materials", MaterialInput, ADMIN)
register_catalog("raw_lots", RawLotInput, TECH)
register_catalog("equipment", EquipmentInput, ADMIN)
register_catalog("equipment_programs", ProgramInput, TECH)
register_catalog("orders", OrderInput, TECH)
register_catalog("departments", DepartmentInput, ADMIN)
register_catalog("roles", RoleInput, ADMIN)
register_catalog("users", UserInput, ADMIN, read_roles=ADMIN)


@router.get("/lookups")
def get_lookups(db: Store, identity: Reader) -> Result:
    tables = ("products", "materials", "equipment", "roles", "departments")
    lists = {
        table: rows(db, f"SELECT * FROM {table} ORDER BY name") for table in tables
    }
    lists["analysts"] = rows(
        db,
        "SELECT u.id, u.name FROM users u JOIN roles r ON r.id=u.role_id WHERE r.code='lab'",
    )
    lists["statuses"] = {
        "recipes": ["draft", "review", "active", "archived"],
        "tech_cards": ["draft", "active", "archived"],
        "orders": ["planned", "in_progress", "completed", "cancelled"],
        "batches": ["planned", "in_progress", "quality", "completed", "blocked"],
        "raw_lots": ["pending", "released", "blocked"],
        "executions": ["pending", "ready", "running", "done", "skipped"],
        "lab_tests": ["open", "done"],
    }
    return Result(data=lists)


@router.get("/raw_lots/{key}/batches")
def trace_raw_lot(
    key: PositiveInt, db: Store, identity: Reader, page: Pagination
) -> Result:
    catalog.catalog_detail(db, "raw_lots", key)
    return page.result(
        rows(
            db,
            """SELECT b.id, b.code, b.status, r.quantity
               FROM batch_raw r JOIN batches b ON b.id=r.batch_id
               WHERE r.raw_lot_id=%s ORDER BY b.id DESC""",
            (key,),
        )
    )
