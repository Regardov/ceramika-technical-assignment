"""FastAPI entry point for the Ceramika production API."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import create_engine
from sqlalchemy.exc import DBAPIError
from starlette.exceptions import HTTPException

from app.api import (
    authentication,
    monitoring,
    production,
    quality,
    references,
    standards,
)
from app.api.common import ErrorInfo, Result
from app.config import database_url
from app.services.validation import BusinessError

logger = logging.getLogger(__name__)

RULE_ERRORS = {
    "active_recipe": "У продукта уже есть действующая рецептура этого типа.",
    "active_card": "У продукта уже есть действующая технологическая карта.",
    "recipe_total": "Сумма долей компонентов должна быть ровно 100%.",
    "recipe_create_draft": "Создайте рецептуру в статусе черновика.",
    "recipe_locked": "Утверждённая или архивная рецептура защищена от изменений.",
    "card_create_draft": "Создайте технологическую карту в статусе черновика.",
    "card_locked": "Утверждённая или архивная карта защищена от изменений.",
    "card_required_step": "Добавьте хотя бы один обязательный шаг.",
    "batch_norms": "Проверьте соответствие заказа, рецептур и технологической карты.",
    "raw_blocked": "Заблокированную партию сырья нельзя использовать.",
    "steps_pending": "Выполните все обязательные шаги технологической карты.",
    "one_raw_test": "У сырья уже есть открытое испытание.",
    "one_batch_test": "У партии уже есть открытое испытание этого типа.",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_engine(
        database_url(),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5, "options": "-c timezone=UTC"},
    )
    app.state.engine = engine
    try:
        yield
    finally:
        engine.dispose()


app = FastAPI(
    title="Ceramika · производственный API",
    version="1.0.0",
    description="Справочники, нормативы, производственные партии и лабораторный контроль.",
    lifespan=lifespan,
)


def failure(status: int, message: str, details=None, headers=None) -> JSONResponse:
    if status == 401 and headers is None:
        headers = {"WWW-Authenticate": "Bearer"}
    result = Result(success=False, error=ErrorInfo(message=message, details=details))
    return JSONResponse(result.model_dump(), status_code=status, headers=headers)


@app.exception_handler(BusinessError)
def handle_business_error(request: Request, error: BusinessError) -> JSONResponse:
    return failure(error.status, str(error))


@app.exception_handler(RequestValidationError)
def handle_invalid_request(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    details = [
        {"field": ".".join(map(str, item["loc"])), "message": item["msg"]}
        for item in error.errors()
    ]
    return failure(422, "Проверьте поля запроса.", details)


@app.exception_handler(HTTPException)
def handle_http_error(request: Request, error: HTTPException) -> JSONResponse:
    return failure(error.status_code, str(error.detail), headers=error.headers)


@app.exception_handler(DBAPIError)
def handle_database_error(request: Request, error: DBAPIError) -> JSONResponse:
    original = error.orig
    sqlstate = getattr(original, "sqlstate", None)
    diagnostics = getattr(original, "diag", None)
    name = getattr(diagnostics, "constraint_name", None)
    message = getattr(diagnostics, "message_primary", None)
    rule = RULE_ERRORS.get(name) or RULE_ERRORS.get(message)
    if rule:
        return failure(409, rule)
    if sqlstate == "23503":
        return failure(
            409, "Запись связана с другими данными. Проверьте идентификаторы и связи."
        )
    if sqlstate == "23505":
        return failure(409, "Запись с такими данными уже существует.")
    if sqlstate in ("23502", "23514", "22001", "22003"):
        return failure(422, "Данные не соответствуют ограничениям базы.")
    if sqlstate in ("40001", "40P01"):
        return failure(
            409, "Операция конфликтует с другим изменением. Повторите запрос."
        )
    logger.error("Database operation failed on %s (%s)", request.url.path, sqlstate)
    return failure(503, "Ошибка при обращении к PostgreSQL.")


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse("/docs")


for router in (authentication, references, standards, production, quality, monitoring):
    app.include_router(router.router, prefix="/api")
