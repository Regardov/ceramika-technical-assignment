"""Versioned formulas and technological cards."""

from typing import Literal

from fastapi import APIRouter
from pydantic import PositiveInt

from app.api.common import Pagination, Reader, Result, Store, Writer
from app.api.schemas import CardContent, CardInput, RecipeContent, RecipeInput
from app.services import catalog, standards

router = APIRouter(tags=["Рецептуры и технологические карты"])


@router.get("/recipes")
def list_recipes(db: Store, identity: Reader, page: Pagination) -> Result:
    identity.allow("technologist", "manager", "admin")
    return page.result(catalog.catalog_list(db, "recipes"))


@router.get("/recipes/{key}")
def get_recipe(key: PositiveInt, db: Store, identity: Reader) -> Result:
    identity.allow("technologist", "manager", "admin")
    return Result(data=standards.recipe_detail(db, key))


@router.post("/recipes", status_code=201)
def create_recipe(payload: RecipeInput, ctx: Writer) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(standards.recipe_write(ctx.db, None, payload.as_data(), ctx.actor))


@router.put("/recipes/{key}")
def replace_recipe(key: PositiveInt, payload: RecipeContent, ctx: Writer) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(standards.recipe_write(ctx.db, key, payload.as_data(), ctx.actor))


@router.post("/recipes/{key}/{action}")
def transition_recipe(
    key: PositiveInt,
    action: Literal["review", "approve", "archive", "rework"],
    ctx: Writer,
) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(standards.publish(ctx.db, "recipes", key, action, ctx.actor))


@router.get("/tech_cards")
def list_cards(db: Store, identity: Reader, page: Pagination) -> Result:
    identity.allow("technologist", "manager", "admin")
    return page.result(catalog.catalog_list(db, "tech_cards"))


@router.get("/tech_cards/{key}")
def get_card(key: PositiveInt, db: Store, identity: Reader) -> Result:
    identity.allow("technologist", "manager", "admin")
    return Result(data=standards.card_detail(db, key))


@router.post("/tech_cards", status_code=201)
def create_card(payload: CardInput, ctx: Writer) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(standards.card_write(ctx.db, None, payload.as_data(), ctx.actor))


@router.put("/tech_cards/{key}")
def replace_card(key: PositiveInt, payload: CardContent, ctx: Writer) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(standards.card_write(ctx.db, key, payload.as_data(), ctx.actor))


@router.post("/tech_cards/{key}/{action}")
def transition_card(
    key: PositiveInt, action: Literal["approve", "archive"], ctx: Writer
) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(standards.publish(ctx.db, "tech_cards", key, action, ctx.actor))
