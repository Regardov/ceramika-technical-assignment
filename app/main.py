"""Ceramika FastAPI backend, PostgreSQL models and local commands."""

import argparse
import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import shutil
import subprocess
import sys
import time
import webbrowser
from collections.abc import Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.request import urlopen

from fastapi import APIRouter, Depends, FastAPI, Query, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, FiniteFloat, PositiveInt
from pydantic import Field as InputField
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    Date,
    Double,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy import text as sql_text
from sqlalchemy import update as sql_update
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.engine import URL, MappingResult, make_url
from sqlalchemy.exc import DBAPIError
from sqlmodel import Field, Session, SQLModel
from starlette.exceptions import HTTPException

# Configuration


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / ".env"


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


# Database models


class Department(SQLModel, table=True):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("name", name="departments_name_key"),)

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    name: str = Field(sa_column=Column(Text, nullable=False))


class Role(SQLModel, table=True):
    __tablename__ = "roles"
    __table_args__ = (UniqueConstraint("code", name="roles_code_key"),)

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    code: str = Field(sa_column=Column(Text, nullable=False))
    name: str = Field(sa_column=Column(Text, nullable=False))


class User(SQLModel, table=True):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("login", name="users_login_key"),)

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    login: str = Field(sa_column=Column(Text, nullable=False))
    password_hash: str = Field(sa_column=Column(Text, nullable=False))
    name: str = Field(sa_column=Column(Text, nullable=False))
    role_id: int = Field(
        sa_column=Column(Integer, ForeignKey("roles.id"), nullable=False)
    )
    department_id: int = Field(
        sa_column=Column(Integer, ForeignKey("departments.id"), nullable=False)
    )
    shift: str | None = Field(default=None, sa_column=Column(Text, nullable=True))


class AuthSession(SQLModel, table=True):
    __tablename__ = "sessions"

    token: str = Field(sa_column=Column(Text, primary_key=True))
    user_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        )
    )
    expires: int = Field(sa_column=Column(BigInteger, nullable=False))


class Product(SQLModel, table=True):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(
            "status = ANY (ARRAY['active'::text, 'archived'::text])",
            name="products_status_check",
        ),
        UniqueConstraint("code", name="products_code_key"),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    code: str = Field(sa_column=Column(Text, nullable=False))
    name: str = Field(sa_column=Column(Text, nullable=False))
    type: str = Field(sa_column=Column(Text, nullable=False))
    format: str = Field(sa_column=Column(Text, nullable=False))
    collection: str = Field(sa_column=Column(Text, nullable=False))
    surface: str = Field(sa_column=Column(Text, nullable=False))
    status: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("'active'")),
    )


class Material(SQLModel, table=True):
    __tablename__ = "materials"
    __table_args__ = (UniqueConstraint("name", name="materials_name_key"),)

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    name: str = Field(sa_column=Column(Text, nullable=False))
    category: str = Field(sa_column=Column(Text, nullable=False))


class RawLot(SQLModel, table=True):
    __tablename__ = "raw_lots"
    __table_args__ = (
        CheckConstraint(
            "quantity > 0::double precision", name="raw_lots_quantity_check"
        ),
        CheckConstraint(
            "status = ANY (ARRAY['pending'::text, 'released'::text, 'blocked'::text])",
            name="raw_lots_status_check",
        ),
        UniqueConstraint("code", name="raw_lots_code_key"),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    code: str = Field(sa_column=Column(Text, nullable=False))
    supplier_code: str = Field(sa_column=Column(Text, nullable=False))
    material_id: int = Field(
        sa_column=Column(Integer, ForeignKey("materials.id"), nullable=False)
    )
    supplier: str = Field(sa_column=Column(Text, nullable=False))
    received: date = Field(sa_column=Column(Date, nullable=False))
    quantity: float = Field(sa_column=Column(Double, nullable=False))
    unit: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("'кг'")),
    )
    location: str = Field(sa_column=Column(Text, nullable=False))
    status: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("'pending'")),
    )


class Equipment(SQLModel, table=True):
    __tablename__ = "equipment"
    __table_args__ = (UniqueConstraint("name", name="equipment_name_key"),)

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    name: str = Field(sa_column=Column(Text, nullable=False))
    kind: str = Field(sa_column=Column(Text, nullable=False))
    line: str = Field(sa_column=Column(Text, nullable=False))
    status: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("'ready'")),
    )


class EquipmentProgram(SQLModel, table=True):
    __tablename__ = "equipment_programs"
    __table_args__ = (
        CheckConstraint(
            "duration > 0::double precision", name="equipment_programs_duration_check"
        ),
        CheckConstraint(
            "pressure >= 0::double precision", name="equipment_programs_pressure_check"
        ),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    equipment_id: int = Field(
        sa_column=Column(Integer, ForeignKey("equipment.id"), nullable=False)
    )
    name: str = Field(sa_column=Column(Text, nullable=False))
    temperature: float | None = Field(
        default=None, sa_column=Column(Double, nullable=True)
    )
    duration: float | None = Field(
        default=None, sa_column=Column(Double, nullable=True)
    )
    pressure: float | None = Field(
        default=None, sa_column=Column(Double, nullable=True)
    )
    notes: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("''")),
    )


class Recipe(SQLModel, table=True):
    __tablename__ = "recipes"
    __table_args__ = (
        CheckConstraint(
            "kind = ANY (ARRAY['mass'::text, 'glaze'::text])", name="recipes_kind_check"
        ),
        CheckConstraint(
            "status = ANY (ARRAY['draft'::text, 'review'::text, 'active'::text, 'archived'::text])",
            name="recipes_status_check",
        ),
        CheckConstraint("version > 0", name="recipes_version_check"),
        UniqueConstraint(
            "product_id", "kind", "version", name="recipes_product_id_kind_version_key"
        ),
        Index(
            "active_recipe",
            "product_id",
            "kind",
            unique=True,
            postgresql_where=sql_text("(status = 'active'::text)"),
        ),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    product_id: int = Field(
        sa_column=Column(Integer, ForeignKey("products.id"), nullable=False)
    )
    kind: str = Field(sa_column=Column(Text, nullable=False))
    version: int = Field(sa_column=Column(Integer, nullable=False))
    status: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("'draft'")),
    )
    author_id: int = Field(
        sa_column=Column(Integer, ForeignKey("users.id"), nullable=False)
    )
    created: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=sql_text("CURRENT_TIMESTAMP"),
        ),
    )
    notes: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("''")),
    )


class RecipeIngredient(SQLModel, table=True):
    __tablename__ = "recipe_items"
    __table_args__ = (
        CheckConstraint(
            "basis_points >= 1 AND basis_points <= 10000",
            name="recipe_items_basis_points_check",
        ),
        CheckConstraint('"position" > 0', name="recipe_items_position_check"),
        CheckConstraint(
            "tolerance >= 0::double precision", name="recipe_items_tolerance_check"
        ),
        UniqueConstraint(
            "recipe_id", "material_id", name="recipe_items_recipe_id_material_id_key"
        ),
        UniqueConstraint(
            "recipe_id", "position", name="recipe_items_recipe_id_position_key"
        ),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    recipe_id: int = Field(
        sa_column=Column(Integer, ForeignKey("recipes.id"), nullable=False)
    )
    material_id: int = Field(
        sa_column=Column(Integer, ForeignKey("materials.id"), nullable=False)
    )
    basis_points: int = Field(sa_column=Column(Integer, nullable=False))
    position: int = Field(sa_column=Column(Integer, nullable=False))
    tolerance: float | None = Field(
        default=None,
        sa_column=Column(Double, nullable=False, server_default=sql_text("0")),
    )


class TechCard(SQLModel, table=True):
    __tablename__ = "tech_cards"
    __table_args__ = (
        CheckConstraint(
            "status = ANY (ARRAY['draft'::text, 'active'::text, 'archived'::text])",
            name="tech_cards_status_check",
        ),
        CheckConstraint("version > 0", name="tech_cards_version_check"),
        UniqueConstraint(
            "product_id", "version", name="tech_cards_product_id_version_key"
        ),
        Index(
            "active_card",
            "product_id",
            unique=True,
            postgresql_where=sql_text("(status = 'active'::text)"),
        ),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    product_id: int = Field(
        sa_column=Column(Integer, ForeignKey("products.id"), nullable=False)
    )
    version: int = Field(sa_column=Column(Integer, nullable=False))
    status: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("'draft'")),
    )
    name: str = Field(sa_column=Column(Text, nullable=False))


class CardStepRecord(SQLModel, table=True):
    __tablename__ = "card_steps"
    __table_args__ = (
        CheckConstraint('"position" > 0', name="card_steps_position_check"),
        CheckConstraint(
            "required = ANY (ARRAY[0, 1])", name="card_steps_required_check"
        ),
        UniqueConstraint("card_id", "position", name="card_steps_card_id_position_key"),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    card_id: int = Field(
        sa_column=Column(Integer, ForeignKey("tech_cards.id"), nullable=False)
    )
    position: int = Field(sa_column=Column(Integer, nullable=False))
    kind: str = Field(sa_column=Column(Text, nullable=False))
    name: str = Field(sa_column=Column(Text, nullable=False))
    instructions: str = Field(sa_column=Column(Text, nullable=False))
    required: int = Field(sa_column=Column(Integer, nullable=False))
    equipment_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("equipment.id"), nullable=True),
    )


class StepParameterRecord(SQLModel, table=True):
    __tablename__ = "step_parameters"
    __table_args__ = (
        CheckConstraint(
            "minimum <= target AND target <= maximum", name="step_parameters_check"
        ),
        CheckConstraint(
            "required = ANY (ARRAY[0, 1])", name="step_parameters_required_check"
        ),
        UniqueConstraint("step_id", "name", name="step_parameters_step_id_name_key"),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    step_id: int = Field(
        sa_column=Column(Integer, ForeignKey("card_steps.id"), nullable=False)
    )
    name: str = Field(sa_column=Column(Text, nullable=False))
    unit: str = Field(sa_column=Column(Text, nullable=False))
    target: float = Field(sa_column=Column(Double, nullable=False))
    minimum: float = Field(sa_column=Column(Double, nullable=False))
    maximum: float = Field(sa_column=Column(Double, nullable=False))
    required: int = Field(sa_column=Column(Integer, nullable=False))


class ProductionOrder(SQLModel, table=True):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="orders_quantity_check"),
        CheckConstraint(
            "status = ANY (ARRAY['planned'::text, 'in_progress'::text, 'completed'::text, 'cancelled'::text])",
            name="orders_status_check",
        ),
        UniqueConstraint("code", name="orders_code_key"),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    code: str = Field(sa_column=Column(Text, nullable=False))
    product_id: int = Field(
        sa_column=Column(Integer, ForeignKey("products.id"), nullable=False)
    )
    quantity: int = Field(sa_column=Column(Integer, nullable=False))
    due: date = Field(sa_column=Column(Date, nullable=False))
    author_id: int = Field(
        sa_column=Column(Integer, ForeignKey("users.id"), nullable=False)
    )
    status: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("'planned'")),
    )


class Batch(SQLModel, table=True):
    __tablename__ = "batches"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="batches_quantity_check"),
        CheckConstraint(
            "status = ANY (ARRAY['planned'::text, 'in_progress'::text, 'quality'::text, 'completed'::text, 'blocked'::text])",
            name="batches_status_check",
        ),
        UniqueConstraint("code", name="batches_code_key"),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    code: str = Field(sa_column=Column(Text, nullable=False))
    order_id: int = Field(
        sa_column=Column(Integer, ForeignKey("orders.id"), nullable=False)
    )
    mass_recipe_id: int = Field(
        sa_column=Column(Integer, ForeignKey("recipes.id"), nullable=False)
    )
    glaze_recipe_id: int = Field(
        sa_column=Column(Integer, ForeignKey("recipes.id"), nullable=False)
    )
    card_id: int = Field(
        sa_column=Column(Integer, ForeignKey("tech_cards.id"), nullable=False)
    )
    line: str = Field(sa_column=Column(Text, nullable=False))
    quantity: int = Field(sa_column=Column(Integer, nullable=False))
    status: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("'planned'")),
    )
    created: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=sql_text("CURRENT_TIMESTAMP"),
        ),
    )
    started: datetime | None = Field(
        default=None, sa_column=Column(TIMESTAMP(precision=0), nullable=True)
    )
    finished: datetime | None = Field(
        default=None, sa_column=Column(TIMESTAMP(precision=0), nullable=True)
    )


class BatchProgram(SQLModel, table=True):
    __tablename__ = "batch_programs"

    batch_id: int = Field(
        sa_column=Column(Integer, ForeignKey("batches.id"), primary_key=True)
    )
    program_id: int = Field(
        sa_column=Column(Integer, ForeignKey("equipment_programs.id"), primary_key=True)
    )


class BatchRawLot(SQLModel, table=True):
    __tablename__ = "batch_raw"
    __table_args__ = (
        CheckConstraint(
            "quantity > 0::double precision", name="batch_raw_quantity_check"
        ),
    )

    batch_id: int = Field(
        sa_column=Column(Integer, ForeignKey("batches.id"), primary_key=True)
    )
    raw_lot_id: int = Field(
        sa_column=Column(Integer, ForeignKey("raw_lots.id"), primary_key=True)
    )
    quantity: float = Field(sa_column=Column(Double, nullable=False))


class StepExecution(SQLModel, table=True):
    __tablename__ = "executions"
    __table_args__ = (
        CheckConstraint(
            "status = ANY (ARRAY['pending'::text, 'ready'::text, 'running'::text, 'done'::text, 'skipped'::text])",
            name="executions_status_check",
        ),
        UniqueConstraint("batch_id", "step_id", name="executions_batch_id_step_id_key"),
        Index(
            "one_current_step",
            "batch_id",
            unique=True,
            postgresql_where=sql_text(
                "(status = ANY (ARRAY['ready'::text, 'running'::text]))"
            ),
        ),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    batch_id: int = Field(
        sa_column=Column(Integer, ForeignKey("batches.id"), nullable=False)
    )
    step_id: int = Field(
        sa_column=Column(Integer, ForeignKey("card_steps.id"), nullable=False)
    )
    status: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("'pending'")),
    )
    started: datetime | None = Field(
        default=None, sa_column=Column(TIMESTAMP(precision=0), nullable=True)
    )
    finished: datetime | None = Field(
        default=None, sa_column=Column(TIMESTAMP(precision=0), nullable=True)
    )
    started_by: int | None = Field(
        default=None, sa_column=Column(Integer, ForeignKey("users.id"), nullable=True)
    )
    finished_by: int | None = Field(
        default=None, sa_column=Column(Integer, ForeignKey("users.id"), nullable=True)
    )
    comment: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("''")),
    )


class StepValue(SQLModel, table=True):
    __tablename__ = "step_values"

    execution_id: int = Field(
        sa_column=Column(Integer, ForeignKey("executions.id"), primary_key=True)
    )
    parameter_id: int = Field(
        sa_column=Column(Integer, ForeignKey("step_parameters.id"), primary_key=True)
    )
    value: float = Field(sa_column=Column(Double, nullable=False))


class TelemetryReading(SQLModel, table=True):
    __tablename__ = "telemetry"

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    equipment_id: int = Field(
        sa_column=Column(Integer, ForeignKey("equipment.id"), nullable=False)
    )
    batch_id: int | None = Field(
        default=None, sa_column=Column(Integer, ForeignKey("batches.id"), nullable=True)
    )
    zone: str = Field(sa_column=Column(Text, nullable=False))
    temperature: float = Field(sa_column=Column(Double, nullable=False))
    recorded: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=sql_text("CURRENT_TIMESTAMP"),
        ),
    )


class LabSpecification(SQLModel, table=True):
    __tablename__ = "lab_specs"
    __table_args__ = (
        CheckConstraint("minimum <= maximum", name="lab_specs_check"),
        CheckConstraint(
            "kind = ANY (ARRAY['raw'::text, 'mass'::text, 'glaze'::text, 'finished'::text])",
            name="lab_specs_kind_check",
        ),
        CheckConstraint(
            "required = ANY (ARRAY[0, 1])", name="lab_specs_required_check"
        ),
        UniqueConstraint("kind", "name", name="lab_specs_kind_name_key"),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    kind: str = Field(sa_column=Column(Text, nullable=False))
    name: str = Field(sa_column=Column(Text, nullable=False))
    unit: str = Field(sa_column=Column(Text, nullable=False))
    minimum: float = Field(sa_column=Column(Double, nullable=False))
    maximum: float = Field(sa_column=Column(Double, nullable=False))
    required: int | None = Field(
        default=None,
        sa_column=Column(Integer, nullable=False, server_default=sql_text("1")),
    )


class LabTest(SQLModel, table=True):
    __tablename__ = "lab_tests"
    __table_args__ = (
        CheckConstraint(
            "kind = 'raw'::text AND raw_lot_id IS NOT NULL AND batch_id IS NULL OR kind <> 'raw'::text AND batch_id IS NOT NULL AND raw_lot_id IS NULL",
            name="lab_tests_check",
        ),
        CheckConstraint(
            "kind = ANY (ARRAY['raw'::text, 'mass'::text, 'glaze'::text, 'finished'::text])",
            name="lab_tests_kind_check",
        ),
        CheckConstraint(
            "result = ANY (ARRAY['pass'::text, 'fail'::text])",
            name="lab_tests_result_check",
        ),
        CheckConstraint(
            "status = ANY (ARRAY['open'::text, 'done'::text])",
            name="lab_tests_status_check",
        ),
        Index(
            "one_batch_test",
            "batch_id",
            "kind",
            unique=True,
            postgresql_where=sql_text("(status = 'open'::text)"),
        ),
        Index(
            "one_raw_test",
            "raw_lot_id",
            unique=True,
            postgresql_where=sql_text("(status = 'open'::text)"),
        ),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    raw_lot_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("raw_lots.id"), nullable=True),
    )
    batch_id: int | None = Field(
        default=None, sa_column=Column(Integer, ForeignKey("batches.id"), nullable=True)
    )
    kind: str = Field(sa_column=Column(Text, nullable=False))
    type: str = Field(sa_column=Column(Text, nullable=False))
    analyst_id: int = Field(
        sa_column=Column(Integer, ForeignKey("users.id"), nullable=False)
    )
    appointed: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=sql_text("CURRENT_TIMESTAMP"),
        ),
    )
    created: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=sql_text("CURRENT_TIMESTAMP"),
        ),
    )
    priority: str = Field(sa_column=Column(Text, nullable=False))
    comment: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("''")),
    )
    status: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("'open'")),
    )
    result: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    finished: datetime | None = Field(
        default=None, sa_column=Column(TIMESTAMP(precision=0), nullable=True)
    )


class LabResult(SQLModel, table=True):
    __tablename__ = "lab_results"

    test_id: int = Field(
        sa_column=Column(Integer, ForeignKey("lab_tests.id"), primary_key=True)
    )
    spec_id: int = Field(
        sa_column=Column(Integer, ForeignKey("lab_specs.id"), primary_key=True)
    )
    value: float | None = Field(default=None, sa_column=Column(Double, nullable=True))


class LabDecisionRecord(SQLModel, table=True):
    __tablename__ = "lab_decisions"
    __table_args__ = (
        CheckConstraint(
            "decision <> 'blocked'::text OR length(TRIM(BOTH FROM comment)) > 0",
            name="lab_decisions_check",
        ),
        CheckConstraint(
            "decision = ANY (ARRAY['released'::text, 'blocked'::text])",
            name="lab_decisions_decision_check",
        ),
        UniqueConstraint("test_id", name="lab_decisions_test_id_key"),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    test_id: int = Field(
        sa_column=Column(Integer, ForeignKey("lab_tests.id"), nullable=False)
    )
    author_id: int = Field(
        sa_column=Column(Integer, ForeignKey("users.id"), nullable=False)
    )
    decision: str = Field(sa_column=Column(Text, nullable=False))
    comment: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("''")),
    )
    created: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=sql_text("CURRENT_TIMESTAMP"),
        ),
    )


class Incident(SQLModel, table=True):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(
            "severity = ANY (ARRAY['warning'::text, 'critical'::text])",
            name="incidents_severity_check",
        ),
        CheckConstraint(
            "state = ANY (ARRAY['open'::text, 'resolved'::text])",
            name="incidents_state_check",
        ),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    batch_id: int = Field(
        sa_column=Column(Integer, ForeignKey("batches.id"), nullable=False)
    )
    execution_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("executions.id"), nullable=True),
    )
    author_id: int = Field(
        sa_column=Column(Integer, ForeignKey("users.id"), nullable=False)
    )
    severity: str = Field(sa_column=Column(Text, nullable=False))
    description: str = Field(sa_column=Column(Text, nullable=False))
    state: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("'open'")),
    )
    resolved_by: int | None = Field(
        default=None, sa_column=Column(Integer, ForeignKey("users.id"), nullable=True)
    )
    resolution: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    created: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=sql_text("CURRENT_TIMESTAMP"),
        ),
    )


class Deviation(SQLModel, table=True):
    __tablename__ = "deviations"

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    execution_id: int = Field(
        sa_column=Column(Integer, ForeignKey("executions.id"), nullable=False)
    )
    parameter_id: int = Field(
        sa_column=Column(Integer, ForeignKey("step_parameters.id"), nullable=False)
    )
    value: float = Field(sa_column=Column(Double, nullable=False))
    comment: str = Field(sa_column=Column(Text, nullable=False))
    created: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=sql_text("CURRENT_TIMESTAMP"),
        ),
    )


class AuditEvent(SQLModel, table=True):
    __tablename__ = "events"

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    batch_id: int | None = Field(
        default=None, sa_column=Column(Integer, ForeignKey("batches.id"), nullable=True)
    )
    user_id: int | None = Field(
        default=None, sa_column=Column(Integer, ForeignKey("users.id"), nullable=True)
    )
    action: str = Field(sa_column=Column(Text, nullable=False))
    entity: str = Field(sa_column=Column(Text, nullable=False))
    entity_id: int = Field(sa_column=Column(Integer, nullable=False))
    detail: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=sql_text("''")),
    )
    created: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=sql_text("CURRENT_TIMESTAMP"),
        ),
    )


class Notification(SQLModel, table=True):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "event_id", name="notifications_user_id_event_id_key"
        ),
    )

    id: int | None = Field(
        default=None, sa_column=Column(Integer, Identity(), primary_key=True)
    )
    user_id: int = Field(
        sa_column=Column(Integer, ForeignKey("users.id"), nullable=False)
    )
    event_id: int = Field(
        sa_column=Column(Integer, ForeignKey("events.id"), nullable=False)
    )
    read_at: datetime | None = Field(
        default=None, sa_column=Column(TIMESTAMP(precision=0), nullable=True)
    )


TABLE_MODELS = {
    model.__tablename__: model
    for model in (
        Department,
        Role,
        User,
        AuthSession,
        Product,
        Material,
        RawLot,
        Equipment,
        EquipmentProgram,
        Recipe,
        RecipeIngredient,
        TechCard,
        CardStepRecord,
        StepParameterRecord,
        ProductionOrder,
        Batch,
        BatchProgram,
        BatchRawLot,
        StepExecution,
        StepValue,
        TelemetryReading,
        LabSpecification,
        LabTest,
        LabResult,
        LabDecisionRecord,
        Incident,
        Deviation,
        AuditEvent,
        Notification,
    )
}


# Validation and database access


class BusinessError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require(condition, message, status=400):
    if not condition:
        raise BusinessError(message, status)


LABELS = {
    "name": "Наименование",
    "code": "Код",
    "description": "Описание",
    "comment": "Комментарий",
    "resolution": "Решение",
    "value": "Значение",
    "line": "Линия",
    "notes": "Комментарий",
    "type": "Тип",
    "format": "Формат",
    "collection": "Коллекция",
    "surface": "Поверхность",
    "due": "Срок",
    "quantity": "Количество",
    "supplier": "Поставщик",
    "password": "Пароль",
    "login": "Логин",
    "current": "Текущий пароль",
}


def text(data, field):
    value = str(data.get(field) or "").strip()
    require(value, f"Заполните поле «{LABELS.get(field, field)}».")
    return value


def number(value):
    require(not isinstance(value, bool) and value not in ("", None), "Введите число.")
    result = float(str(value).replace(",", "."))
    require(math.isfinite(result), "Введите конечное число.")
    return result


def integer(value):
    result = number(value)
    require(result.is_integer() and abs(result) < 2**53, "Введите целое число.")
    return int(result)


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


# Audit and authentication


def audit(db, user, action, table, key, detail="", batch_id=None, alert=False):
    event = insert(
        db,
        "events",
        dict(
            user_id=user,
            action=action,
            entity=table,
            entity_id=key,
            detail=detail,
            batch_id=batch_id,
        ),
    )
    if alert:
        db.execute(
            """INSERT INTO notifications(user_id,event_id)
            SELECT u.id,%s FROM users u JOIN roles r ON r.id=u.role_id
            WHERE r.code IN ('technologist','operator','lab','manager')""",
            (event,),
        )
    return event


def list_events(db, batch=None, table=None, key=None):
    sql = """SELECT e.*,COALESCE(u.name,'Система') author FROM events e LEFT JOIN users u ON e.user_id=u.id"""
    if table:
        return rows(
            db,
            sql + " WHERE e.entity=%s AND e.entity_id=%s ORDER BY e.id DESC",
            (table, key),
        )
    if batch:
        return rows(db, sql + " WHERE e.batch_id=%s ORDER BY e.id DESC", (batch,))
    return rows(db, sql + " ORDER BY e.id DESC LIMIT 100")


USER_QUERY = """SELECT u.id,u.login,u.name,u.shift,r.code role,r.name role_name,d.name department,
 u.password_hash FROM users u JOIN roles r ON r.id=u.role_id JOIN departments d ON d.id=u.department_id"""


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310000)
    return salt.hex() + "$" + digest.hex()


SESSION_DURATION_SECONDS = 12 * 60 * 60


def verify_password(password, stored_hash):
    salt = bytes.fromhex(stored_hash.split("$", 1)[0])
    return hmac.compare_digest(stored_hash, hash_password(password, salt))


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def login_user(db, data):
    user = one(db, USER_QUERY + " WHERE u.login=%s", (text(data, "login"),))
    password = text(data, "password")
    require(
        user and verify_password(password, user["password_hash"]),
        "Проверьте логин и пароль.",
        401,
    )
    user.pop("password_hash")
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute("DELETE FROM sessions WHERE expires<=%s", (now,))
    db.execute(
        "INSERT INTO sessions(token, user_id, expires) VALUES (%s, %s, %s)",
        (token_digest(token), user["id"], now + SESSION_DURATION_SECONDS),
    )
    return {"user": user, "token": token}


def authenticate(db, token):
    user = one(
        db,
        USER_QUERY
        + " JOIN sessions s ON s.user_id=u.id WHERE s.token=%s AND s.expires>%s",
        (token_digest(token), int(time.time())),
    )
    require(user, "Сеанс завершён. Войдите снова.", 401)
    password_hash = user.pop("password_hash")
    return user, password_hash


def logout_user(db, token):
    db.execute("DELETE FROM sessions WHERE token=%s", (token_digest(token),))
    return {}


def change_user_password(db, user_id, token, password_hash, data):
    require(
        verify_password(text(data, "current"), password_hash), "Текущий пароль неверен."
    )
    password = text(data, "password")
    require(len(password) >= 8, "Новый пароль должен содержать минимум 8 символов.")
    update(db, "users", user_id, {"password_hash": hash_password(password)})
    db.execute(
        "DELETE FROM sessions WHERE user_id=%s AND token<>%s",
        (user_id, token_digest(token)),
    )
    audit(db, user_id, "Изменён пароль", "users", user_id)
    return {}


# Production workflows


def create_incident(db, batch_id, data, actor):
    entity(db, "batches", batch_id)
    execution_id = None
    if data.get("execution_id"):
        execution = entity(db, "executions", integer(data["execution_id"]))
        require(execution["batch_id"] == batch_id, "Шаг относится к другой партии.")
        execution_id = execution["id"]

    severity = data["severity"]
    incident_id = insert(
        db,
        "incidents",
        {
            "batch_id": batch_id,
            "execution_id": execution_id,
            "author_id": actor,
            "severity": severity,
            "description": text(data, "description"),
        },
    )
    event = "Критический инцидент" if severity == "critical" else "Предупреждение"
    audit(
        db,
        actor,
        event,
        "incidents",
        incident_id,
        data["description"],
        batch_id,
        alert=True,
    )
    return entity(db, "incidents", incident_id)


def close_incident(db, incident_id, data, actor):
    incident = entity(db, "incidents", incident_id)
    require(incident["state"] == "open", "Инцидент уже закрыт.")
    resolution = text(data, "resolution")
    update(
        db,
        "incidents",
        incident_id,
        {"state": "resolved", "resolution": resolution, "resolved_by": actor},
    )
    audit(
        db,
        actor,
        "Инцидент закрыт",
        "incidents",
        incident_id,
        resolution,
        incident["batch_id"],
        alert=True,
    )
    return entity(db, "incidents", incident_id)


BATCH_QUERY = """SELECT b.*,o.code order_code,p.id product_id,p.name product,p.code product_code,
 m.version mass_version,g.version glaze_version,t.version card_version,
 COALESCE(cs.name,'') current_step,COALESCE(e.status,'') step_status,
 (SELECT COUNT(*) FROM incidents i WHERE i.batch_id=b.id AND i.state='open' AND i.severity='warning')
 + (SELECT COUNT(*) FROM deviations d JOIN executions ex ON ex.id=d.execution_id WHERE ex.batch_id=b.id) warning,
 (SELECT COUNT(*) FROM incidents i WHERE i.batch_id=b.id AND i.state='open' AND i.severity='critical') critical,
 (SELECT COUNT(*) FROM executions ex WHERE ex.batch_id=b.id AND ex.status='done') done,
 (SELECT COUNT(*) FROM executions ex WHERE ex.batch_id=b.id) total
 FROM batches b JOIN orders o ON o.id=b.order_id JOIN products p ON p.id=o.product_id
 JOIN recipes m ON m.id=b.mass_recipe_id JOIN recipes g ON g.id=b.glaze_recipe_id
 JOIN tech_cards t ON t.id=b.card_id LEFT JOIN executions e ON e.batch_id=b.id AND e.status IN ('ready','running')
 LEFT JOIN card_steps cs ON cs.id=e.step_id"""


def find_batches(db, active=False):
    where = (
        " WHERE b.status IN ('planned','in_progress','quality','blocked')"
        if active
        else ""
    )
    return rows(db, BATCH_QUERY + where + " ORDER BY b.id DESC")


def batch_detail(db, key):
    result = one(db, BATCH_QUERY + " WHERE b.id=%s", (key,))
    require(result, "Партия не найдена.", 404)
    result["steps"] = rows(
        db,
        """SELECT e.*,s.position,s.kind,s.name,s.instructions,s.required,
        s.equipment_id,q.name equipment,q.status equipment_status
        FROM executions e JOIN card_steps s ON s.id=e.step_id LEFT JOIN equipment q ON q.id=s.equipment_id
        WHERE e.batch_id=%s ORDER BY s.position""",
        (key,),
    )
    for step in result["steps"]:
        step["parameters"] = rows(
            db,
            """SELECT p.*,v.value FROM step_parameters p LEFT JOIN step_values v
            ON v.parameter_id=p.id AND v.execution_id=%s WHERE p.step_id=%s ORDER BY p.id""",
            (step["id"], step["step_id"]),
        )
    result["raw"] = rows(
        db,
        """SELECT l.id,l.code,m.name material,b.quantity,l.unit,l.status FROM batch_raw b
        JOIN raw_lots l ON l.id=b.raw_lot_id JOIN materials m ON m.id=l.material_id WHERE b.batch_id=%s""",
        (key,),
    )
    result["programs"] = rows(
        db,
        """SELECT p.*,e.name equipment FROM batch_programs b
        JOIN equipment_programs p ON p.id=b.program_id JOIN equipment e ON e.id=p.equipment_id WHERE b.batch_id=%s""",
        (key,),
    )
    result["incidents"] = rows(
        db, "SELECT * FROM incidents WHERE batch_id=%s ORDER BY id DESC", (key,)
    )
    result["deviations"] = rows(
        db,
        """SELECT d.*,s.name step,p.name parameter,p.target,p.unit
        FROM deviations d JOIN executions e ON e.id=d.execution_id JOIN card_steps s ON s.id=e.step_id
        JOIN step_parameters p ON p.id=d.parameter_id WHERE e.batch_id=%s ORDER BY d.id DESC""",
        (key,),
    )
    result["events"] = list_events(db, key)
    return result


def create_production_batch(db, data, actor):
    order = entity(db, "orders", integer(data["order_id"]))
    require(order["status"] in ("planned", "in_progress"), "Заказ закрыт.")
    recipes = {
        row["kind"]: row["id"]
        for row in rows(
            db,
            "SELECT id,kind FROM recipes WHERE product_id=%s AND status='active'",
            (order["product_id"],),
        )
    }
    card = one(
        db,
        "SELECT id FROM tech_cards WHERE product_id=%s AND status='active'",
        (order["product_id"],),
    )
    require(
        card and set(recipes) == {"mass", "glaze"},
        "Утвердите обе рецептуры и технологическую карту.",
    )
    line = text(data, "line")
    require(
        not one(
            db,
            """SELECT e.id FROM card_steps s JOIN equipment e ON e.id=s.equipment_id
        WHERE s.card_id=%s AND e.line<>%s LIMIT 1""",
            (card["id"], line),
        ),
        "Оборудование технологической карты относится к другой линии.",
    )
    key = insert(
        db,
        "batches",
        dict(
            code=text(data, "code"),
            order_id=order["id"],
            mass_recipe_id=recipes["mass"],
            glaze_recipe_id=recipes["glaze"],
            card_id=card["id"],
            line=line,
            quantity=integer(data["quantity"]),
        ),
    )
    for raw in data.get("raw", []):
        add_raw(db, key, raw)
    for program_id in data.get("programs", []):
        add_program(db, key, program_id)
    db.execute(
        "INSERT INTO executions(batch_id,step_id) SELECT %s,id FROM card_steps WHERE card_id=%s",
        (key, card["id"]),
    )
    audit(db, actor, "Сформирована партия", "batches", key, batch_id=key)
    return batch_detail(db, key)


def add_raw(db, key, data):
    raw = entity(db, "raw_lots", integer(data["raw_lot_id"]))
    require(raw["status"] == "released", "Сырьё должно иметь допуск лаборатории.")
    insert(
        db,
        "batch_raw",
        dict(batch_id=key, raw_lot_id=raw["id"], quantity=number(data["quantity"])),
    )


def add_program(db, key, program_id):
    program = entity(db, "equipment_programs", integer(program_id))
    batch = entity(db, "batches", key)
    equipment = entity(db, "equipment", program["equipment_id"])
    require(
        equipment["line"] == batch["line"],
        "Программа должна относиться к оборудованию линии партии.",
    )
    db.execute(
        """DELETE FROM batch_programs WHERE batch_id=%s AND program_id IN
        (SELECT id FROM equipment_programs WHERE equipment_id=%s)""",
        (key, equipment["id"]),
    )
    insert(db, "batch_programs", dict(batch_id=key, program_id=program["id"]))


def launch_production_batch(db, key, actor):
    batch = entity(db, "batches", key)
    require(batch["status"] == "planned", "Партия уже запускалась.")
    require(
        not one(
            db,
            """SELECT l.id FROM batch_raw r JOIN raw_lots l ON l.id=r.raw_lot_id
        WHERE r.batch_id=%s AND l.status<>'released'""",
            (key,),
        ),
        "В составе есть сырьё без допуска.",
    )
    missing = rows(
        db,
        """SELECT DISTINCT m.name FROM recipe_items i JOIN materials m ON m.id=i.material_id
        WHERE i.recipe_id IN (%s,%s) AND NOT EXISTS(SELECT 1 FROM batch_raw r JOIN raw_lots l ON l.id=r.raw_lot_id
        WHERE r.batch_id=%s AND l.material_id=i.material_id AND l.status='released') ORDER BY m.name""",
        (batch["mass_recipe_id"], batch["glaze_recipe_id"], key),
    )
    require(
        not missing,
        "Добавьте допущенное сырьё: " + ", ".join(m["name"] for m in missing),
    )
    first = one(
        db,
        """SELECT e.id FROM executions e JOIN card_steps s ON s.id=e.step_id
        WHERE e.batch_id=%s ORDER BY s.position LIMIT 1""",
        (key,),
    )
    require(first, "В технологической карте отсутствуют шаги.")
    db.execute(
        "UPDATE batches SET status='in_progress',started=CURRENT_TIMESTAMP WHERE id=%s",
        (key,),
    )
    db.execute(
        "UPDATE orders SET status='in_progress' WHERE id=%s AND status='planned'",
        (batch["order_id"],),
    )
    update(db, "executions", first["id"], {"status": "ready"})
    audit(db, actor, "Партия запущена", "batches", key, batch_id=key)
    return batch_detail(db, key)


def run_step(db, batch_id, execution_id, action, data, actor):
    execution = entity(db, "executions", execution_id)
    batch = entity(db, "batches", batch_id)
    require(
        execution["batch_id"] == batch_id and batch["status"] == "in_progress",
        "Шаг недоступен.",
    )
    step = entity(db, "card_steps", execution["step_id"])
    if action in ("finish", "skip"):
        blocking_incident = one(
            db,
            "SELECT id FROM incidents WHERE batch_id=%s AND severity='critical' AND state='open'",
            (batch_id,),
        )
        require(
            not blocking_incident,
            "Технолог должен закрыть критический инцидент перед завершением шага.",
        )
    if action == "start":
        require(
            execution["status"] == "ready",
            "Начать можно текущий шаг со статусом «Готов к запуску».",
        )
        db.execute(
            "UPDATE executions SET status='running', started=CURRENT_TIMESTAMP, started_by=%s WHERE id=%s",
            (actor, execution_id),
        )
        audit(
            db, actor, "Шаг начат", "executions", execution_id, step["name"], batch_id
        )
        return batch_detail(db, batch_id)
    if action == "skip":
        require(
            not step["required"] and execution["status"] == "ready",
            "Пропустить можно только необязательный шаг.",
        )
        status, event = "skipped", "Шаг пропущен"
    else:
        require(execution["status"] == "running", "Сначала начните шаг.")
        write_step_values(db, execution, data, actor, final=action == "finish")
        if action == "save":
            audit(
                db,
                actor,
                "Сохранены фактические параметры",
                "executions",
                execution_id,
                step["name"],
                batch_id,
            )
            return batch_detail(db, batch_id)
        status, event = "done", "Шаг завершён"

    db.execute(
        "UPDATE executions SET status=%s, finished=CURRENT_TIMESTAMP, finished_by=%s WHERE id=%s",
        (status, actor, execution_id),
    )
    audit(db, actor, event, "executions", execution_id, step["name"], batch_id)
    advance_step(db, batch_id, actor)
    return batch_detail(db, batch_id)


def write_step_values(db, execution, data, actor, *, final):
    execution_id = execution["id"]
    supplied = data.get("values", {})
    require(isinstance(supplied, dict), "Укажите фактические значения шага.")
    comment = str(data.get("comment", "")).strip()
    parameters = rows(
        db, "SELECT * FROM step_parameters WHERE step_id=%s", (execution["step_id"],)
    )
    for parameter in parameters:
        parameter_id = parameter["id"]
        raw = supplied.get(str(parameter_id))
        if raw in (None, ""):
            require(
                not final or not parameter["required"],
                f"Заполните параметр «{parameter['name']}».",
            )
            db.execute(
                "DELETE FROM step_values WHERE execution_id=%s AND parameter_id=%s",
                (execution_id, parameter_id),
            )
            continue

        actual = number(raw)
        outside = not parameter["minimum"] <= actual <= parameter["maximum"]
        require(
            not outside or comment, f"Укажите причину отклонения «{parameter['name']}»."
        )
        db.execute(
            """INSERT INTO step_values(execution_id, parameter_id, value) VALUES(%s, %s, %s)
               ON CONFLICT(execution_id, parameter_id) DO UPDATE SET value=excluded.value""",
            (execution_id, parameter_id, actual),
        )
        if outside and final:
            insert(
                db,
                "deviations",
                dict(
                    execution_id=execution_id,
                    parameter_id=parameter_id,
                    value=actual,
                    comment=comment,
                ),
            )
            audit(
                db,
                actor,
                "Зафиксировано отклонение",
                "executions",
                execution_id,
                parameter["name"],
                execution["batch_id"],
                alert=True,
            )
    update(db, "executions", execution_id, {"comment": comment})


def advance_step(db, batch_id, actor):
    next_step = one(
        db,
        """SELECT e.id FROM executions e
           JOIN card_steps s ON s.id=e.step_id
           WHERE e.batch_id=%s AND e.status='pending'
           ORDER BY s.position LIMIT 1""",
        (batch_id,),
    )
    if next_step:
        update(db, "executions", next_step["id"], {"status": "ready"})
    else:
        update(db, "batches", batch_id, {"status": "quality"})
        audit(
            db,
            actor,
            "Партия передана на контроль качества",
            "batches",
            batch_id,
            batch_id=batch_id,
            alert=True,
        )


# Catalogs and production standards


CATALOGS = {
    "products": ("code", "name", "type", "format", "collection", "surface", "status"),
    "materials": ("name", "category"),
    "equipment": ("name", "kind", "line", "status"),
    "roles": ("code", "name"),
    "departments": ("name",),
    "raw_lots": (
        "code",
        "supplier_code",
        "material_id",
        "supplier",
        "received",
        "quantity",
        "unit",
        "location",
    ),
    "orders": ("code", "product_id", "quantity", "due", "status"),
    "equipment_programs": (
        "equipment_id",
        "name",
        "temperature",
        "duration",
        "pressure",
        "notes",
    ),
}


LISTS = {
    "raw_lots": """SELECT l.*, m.name material FROM raw_lots l JOIN materials m ON m.id=l.material_id""",
    "products": """SELECT p.*,(SELECT version FROM recipes WHERE product_id=p.id AND kind='mass' AND status='active') mass,
        (SELECT version FROM recipes WHERE product_id=p.id AND kind='glaze' AND status='active') glaze,
        (SELECT version FROM tech_cards WHERE product_id=p.id AND status='active') card FROM products p""",
    "recipes": "SELECT r.*,p.name product,u.name author FROM recipes r JOIN products p ON p.id=r.product_id JOIN users u ON u.id=r.author_id",
    "tech_cards": "SELECT c.*,p.name product FROM tech_cards c JOIN products p ON p.id=c.product_id",
    "orders": "SELECT o.*,p.name product FROM orders o JOIN products p ON p.id=o.product_id",
    "equipment_programs": "SELECT p.*,e.name equipment,e.line,q.id assigned FROM equipment_programs p JOIN equipment e ON e.id=p.equipment_id LEFT JOIN (SELECT MIN(program_id) id FROM batch_programs GROUP BY program_id) q ON q.id=p.id",
    "incidents": "SELECT i.*,b.code batch,u.name author FROM incidents i JOIN batches b ON b.id=i.batch_id JOIN users u ON u.id=i.author_id",
    "users": """SELECT u.id,u.login,u.name,u.role_id,u.department_id,u.shift,r.name role,d.name department
        FROM users u JOIN roles r ON r.id=u.role_id JOIN departments d ON d.id=u.department_id""",
}


def write_catalog(db, group, key, data, actor):
    result = {}
    for field in CATALOGS[group]:
        if field not in data:
            continue
        if field in ("product_id", "equipment_id", "material_id") or (
            field == "quantity" and group == "orders"
        ):
            result[field] = integer(data[field])
        elif field in ("temperature", "duration", "pressure", "quantity"):
            result[field] = None if data[field] in ("", None) else number(data[field])
        elif field == "notes":
            result[field] = str(data[field])
        else:
            result[field] = text(data, field)
    if key:
        record = entity(db, group, key)
        if group == "roles":
            require(
                record["code"] == result["code"],
                "Код роли после создания менять нельзя.",
            )
        if group == "raw_lots":
            require(
                record["material_id"] == result["material_id"]
                or record["status"] == "pending",
                "Нельзя менять материал сырья после решения лаборатории.",
            )
        if group == "orders":
            require(
                not result
                or not one(db, "SELECT id FROM batches WHERE order_id=%s", (key,)),
                "По заказу уже сформированы партии.",
            )
        if group == "equipment_programs":
            require(
                not one(
                    db,
                    "SELECT batch_id FROM batch_programs WHERE program_id=%s",
                    (key,),
                ),
                "Создайте новую программу. Эта версия назначена партии.",
            )
        update(db, group, key, result)
    else:
        if group == "orders":
            result["author_id"] = actor
            require(
                entity(db, "products", result["product_id"])["status"] == "active",
                "Продукт в архиве.",
            )
        key = insert(db, group, result)
    audit(
        db, actor, "Запись справочника сохранена", group, key, result.get("status", "")
    )
    return entity(db, group, key)


def catalog_list(db, group):
    sql = LISTS.get(group, f"SELECT * FROM {group}")
    return rows(db, f"SELECT * FROM ({sql}) ORDER BY id DESC")


def catalog_detail(db, group, key):
    if group == "users":
        record = one(db, LISTS[group] + " WHERE u.id=%s", (key,))
        require(record, "Запись не найдена.", 404)
        return record

    record = entity(db, group, key)
    record["history"] = list_events(db, table=group, key=key)
    if group == "products":
        record["related"] = {
            "recipes": rows(db, LISTS["recipes"] + " WHERE r.product_id=%s", (key,)),
            "cards": rows(db, LISTS["tech_cards"] + " WHERE c.product_id=%s", (key,)),
            "batches": rows(db, BATCH_QUERY + " WHERE p.id=%s", (key,)),
        }
    return record


def delete_catalog(db, group, key, actor):
    require(key, "Укажите запись.")
    if group == "products":
        return write_catalog(db, group, key, {"status": "archived"}, actor)
    entity(db, group, key)
    db.execute(f"DELETE FROM {group} WHERE id=%s", (key,))
    audit(db, actor, "Запись удалена", group, key)
    return {}


def write_user(db, user_id, data, actor):
    fields = {
        "login": text(data, "login"),
        "name": text(data, "name"),
        "role_id": integer(data["role_id"]),
        "department_id": integer(data["department_id"]),
        "shift": data.get("shift"),
    }
    password = data.get("password")
    if password:
        require(len(password) >= 8, "Пароль должен содержать минимум 8 символов.")
        fields["password_hash"] = hash_password(password)
    if user_id:
        entity(db, "users", user_id)
        update(db, "users", user_id, fields)
        db.execute("DELETE FROM sessions WHERE user_id=%s", (user_id,))
    else:
        require("password_hash" in fields, "Введите пароль.")
        user_id = insert(db, "users", fields)
    audit(db, actor, "Пользователь сохранён", "users", user_id)
    return one(db, LISTS["users"] + " WHERE u.id=%s", (user_id,))


def delete_user(db, user_id, actor):
    require(user_id and user_id != actor, "Текущую учётную запись нельзя удалить.")
    entity(db, "users", user_id)
    db.execute("DELETE FROM users WHERE id=%s", (user_id,))
    audit(db, actor, "Пользователь удалён", "users", user_id)
    return {}


def recipe_detail(db, key):
    rec = entity(db, "recipes", key)
    rec["components"] = rows(
        db,
        """SELECT i.*,m.name material,i.basis_points/100.0 share
        FROM recipe_items i JOIN materials m ON m.id=i.material_id WHERE recipe_id=%s ORDER BY position""",
        (key,),
    )
    rec["history"] = list_events(db, table="recipes", key=key)
    return rec


def recipe_write(db, key, data, actor):
    if key:
        recipe = entity(db, "recipes", key)
        require(recipe["status"] == "draft", "Состав можно редактировать в черновике.")
        update(db, "recipes", key, {"notes": str(data.get("notes", ""))})
    else:
        product = integer(data["product_id"])
        kind = data["kind"]
        version = db.execute(
            "SELECT COALESCE(MAX(version),0)+1 AS version FROM recipes WHERE product_id=%s AND kind=%s",
            (product, kind),
        ).fetchone()["version"]
        key = insert(
            db,
            "recipes",
            dict(
                product_id=product,
                kind=kind,
                version=version,
                author_id=actor,
                notes=str(data.get("notes", "")),
            ),
        )
    db.execute("DELETE FROM recipe_items WHERE recipe_id=%s", (key,))
    for position, item in enumerate(data.get("components", []), 1):
        share = round(number(item["share"]) * 100, 8)
        require(share.is_integer(), "Доли задаются с точностью до 0,01%.")
        insert(
            db,
            "recipe_items",
            dict(
                recipe_id=key,
                material_id=integer(item["material_id"]),
                basis_points=int(share),
                position=position,
                tolerance=number(item.get("tolerance", 0)),
            ),
        )
    audit(db, actor, "Сохранена рецептура", "recipes", key)
    return recipe_detail(db, key)


def publish(db, table, key, action, actor):
    target = {
        "approve": "active",
        "review": "review",
        "archive": "archived",
        "rework": "draft",
    }[action]
    record = entity(db, table, key)
    transitions = {
        "recipes": {
            "draft": {"review", "active", "archived"},
            "review": {"active", "draft", "archived"},
            "active": {"archived"},
        },
        "tech_cards": {"draft": {"active", "archived"}, "active": {"archived"}},
    }
    require(
        target in transitions[table].get(record["status"], ()),
        "Этот переход статуса недоступен.",
    )
    if target == "active":
        if table == "recipes":
            others = rows(
                db,
                "SELECT id FROM recipes WHERE product_id=%s AND kind=%s AND status='active'",
                (record["product_id"], record["kind"]),
            )
        else:
            require(
                one(
                    db,
                    "SELECT id FROM card_steps WHERE card_id=%s AND required=1",
                    (key,),
                ),
                "Добавьте хотя бы один обязательный шаг.",
            )
            others = rows(
                db,
                "SELECT id FROM tech_cards WHERE product_id=%s AND status='active'",
                (record["product_id"],),
            )
        for other in others:
            update(db, table, other["id"], {"status": "archived"})
            audit(db, actor, "Архивирована предыдущая версия", table, other["id"])
    update(db, table, key, {"status": target})
    audit(
        db,
        actor,
        {
            "active": "Версия утверждена",
            "review": "Отправлено на согласование",
            "archived": "Версия архивирована",
            "draft": "Возвращено на доработку",
        }[target],
        table,
        key,
    )
    return entity(db, table, key)


def card_detail(db, key):
    card = entity(db, "tech_cards", key)
    card["steps"] = rows(
        db,
        """SELECT s.*,e.name equipment FROM card_steps s LEFT JOIN equipment e ON e.id=s.equipment_id
        WHERE s.card_id=%s ORDER BY s.position""",
        (key,),
    )
    for step in card["steps"]:
        step["parameters"] = rows(
            db,
            "SELECT * FROM step_parameters WHERE step_id=%s ORDER BY id",
            (step["id"],),
        )
    card["history"] = list_events(db, table="tech_cards", key=key)
    return card


def card_write(db, key, data, actor):
    name = text(data, "name")
    if key:
        require(
            entity(db, "tech_cards", key)["status"] == "draft",
            "Редактировать можно только черновик карты.",
        )
        update(db, "tech_cards", key, {"name": name})
        db.execute(
            "DELETE FROM step_parameters WHERE step_id IN (SELECT id FROM card_steps WHERE card_id=%s)",
            (key,),
        )
        db.execute("DELETE FROM card_steps WHERE card_id=%s", (key,))
    else:
        product = integer(data["product_id"])
        version = db.execute(
            "SELECT COALESCE(MAX(version),0)+1 AS version FROM tech_cards WHERE product_id=%s",
            (product,),
        ).fetchone()["version"]
        key = insert(
            db, "tech_cards", dict(product_id=product, version=version, name=name)
        )
    for pos, step in enumerate(data.get("steps", []), 1):
        step_id = insert(
            db,
            "card_steps",
            dict(
                card_id=key,
                position=pos,
                kind=text(step, "kind"),
                name=text(step, "name"),
                instructions=step.get("instructions", ""),
                required=integer(step.get("required", 1)),
                equipment_id=integer(step["equipment_id"])
                if step.get("equipment_id")
                else None,
            ),
        )
        for param in step.get("parameters", []):
            insert(
                db,
                "step_parameters",
                dict(
                    step_id=step_id,
                    name=text(param, "name"),
                    unit=text(param, "unit"),
                    target=number(param["target"]),
                    minimum=number(param["minimum"]),
                    maximum=number(param["maximum"]),
                    required=integer(param.get("required", 1)),
                ),
            )
    audit(db, actor, "Сохранена технологическая карта", "tech_cards", key)
    return card_detail(db, key)


# Laboratory, telemetry and reports


def lab_specifications(db, kind):
    return rows(db, "SELECT * FROM lab_specs WHERE kind=%s ORDER BY id", (kind,))


def target_detail(db, kind, target_id):
    target = next(
        (entry for entry in lab_queue(db, kind) if entry["id"] == target_id), None
    )
    require(target, "Объект контроля не найден.", 404)
    field = "raw_lot_id" if kind == "raw" else "batch_id"
    decisions = rows(
        db,
        f"""SELECT d.*, u.name author
            FROM lab_decisions d
            JOIN lab_tests t ON t.id=d.test_id
            JOIN users u ON u.id=d.author_id
            WHERE t.{field}=%s AND t.kind=%s
            ORDER BY d.id DESC""",
        (target_id, kind),
    )
    return {
        "target": target,
        "tests": tests_for(db, kind, target_id),
        "decisions": decisions,
    }


def protocols(db):
    return rows(
        db,
        """SELECT t.*, u.name analyst, COALESCE(r.code,b.code) target
           FROM lab_tests t
           JOIN users u ON u.id=t.analyst_id
           LEFT JOIN raw_lots r ON r.id=t.raw_lot_id
           LEFT JOIN batches b ON b.id=t.batch_id
           WHERE t.status='done'
           ORDER BY t.id DESC""",
    )


def test_detail(db, key):
    lab = one(
        db,
        """SELECT t.*,u.name analyst FROM lab_tests t JOIN users u ON u.id=t.analyst_id WHERE t.id=%s""",
        (key,),
    )
    require(lab, "Испытание не найдено.", 404)
    lab["parameters"] = rows(
        db,
        """SELECT s.*,r.value FROM lab_results r JOIN lab_specs s ON s.id=r.spec_id
        WHERE r.test_id=%s ORDER BY s.id""",
        (key,),
    )
    lab["decisions"] = rows(
        db,
        """SELECT d.*,u.name author FROM lab_decisions d JOIN users u ON u.id=d.author_id
        WHERE d.test_id=%s ORDER BY d.id DESC""",
        (key,),
    )
    return lab


def lab_queue(db, kind):
    if kind == "raw":
        return rows(
            db,
            """SELECT r.*,m.name material,m.category,
            (SELECT MAX(created) FROM lab_tests WHERE raw_lot_id=r.id) last_test
            FROM raw_lots r JOIN materials m ON m.id=r.material_id ORDER BY r.id DESC""",
        )
    require(kind in ("mass", "glaze", "finished"), "Неизвестная очередь контроля.")
    return rows(
        db,
        """SELECT b.id,b.code,p.name product,b.line,b.status,
        (SELECT d.decision FROM lab_decisions d JOIN lab_tests t ON t.id=d.test_id
          WHERE t.batch_id=b.id AND t.kind=%s ORDER BY d.id DESC LIMIT 1) decision,
        (SELECT MAX(created) FROM lab_tests WHERE batch_id=b.id AND kind=%s) last_test
        FROM batches b JOIN orders o ON o.id=b.order_id JOIN products p ON p.id=o.product_id
        WHERE b.status IN ('in_progress','quality','completed','blocked')
        AND (%s<>'finished' OR b.status IN ('quality','completed','blocked')) ORDER BY b.id DESC""",
        (kind, kind, kind),
    )


def tests_for(db, kind, key):
    id_field = "raw_lot_id" if kind == "raw" else "batch_id"
    return rows(
        db,
        f"""SELECT t.*,u.name analyst FROM lab_tests t JOIN users u ON u.id=t.analyst_id
        WHERE t.{id_field}=%s AND t.kind=%s ORDER BY t.id DESC""",
        (key, kind),
    )


def create_lab_test(db, data, actor):
    kind, target = data["kind"], integer(data["target"])
    target_row = entity(db, "raw_lots" if kind == "raw" else "batches", target)
    if kind == "finished":
        require(
            target_row["status"] in ("quality", "blocked"),
            "Готовая продукция ещё не передана лаборатории.",
        )
    elif kind != "raw":
        require(
            target_row["status"] == "in_progress",
            "Промежуточный контроль доступен в производстве.",
        )
    require(
        not any(t["status"] == "open" for t in tests_for(db, kind, target)),
        "Откройте уже назначенное испытание.",
    )
    specs = rows(db, "SELECT id,required FROM lab_specs WHERE kind=%s", (kind,))
    chosen = {integer(x) for x in data.get("spec_ids", [spec["id"] for spec in specs])}
    require(
        chosen
        and chosen <= {x["id"] for x in specs}
        and {x["id"] for x in specs if x["required"]} <= chosen,
        "Выберите все обязательные параметры из спецификации.",
    )
    analyst = integer(data.get("analyst_id") or actor)
    person = one(db, USER_QUERY + " WHERE u.id=%s", (analyst,))
    require(person and person["role"] == "lab", "Исполнителем должен быть лаборант.")
    info = dict(
        kind=kind,
        raw_lot_id=target if kind == "raw" else None,
        batch_id=target if kind != "raw" else None,
        type=text(data, "type"),
        analyst_id=analyst,
        priority=text(data, "priority"),
        comment=data.get("comment", ""),
    )
    if data.get("appointed"):
        info["appointed"] = data["appointed"]
    key = insert(db, "lab_tests", info)
    for spec in chosen:
        insert(db, "lab_results", dict(test_id=key, spec_id=spec))
    audit(
        db,
        actor,
        "Назначено лабораторное испытание",
        "lab_tests",
        key,
        batch_id=info["batch_id"],
    )
    return test_detail(db, key)


def lab_action(db, test_id, action, data, actor):
    test = test_detail(db, test_id)
    if action == "decide":
        record_decision(db, test, data, actor)
    else:
        record_measurements(db, test, data, actor, final=action == "finish")
    return test_detail(db, test_id)


def record_decision(db, test, data, actor):
    decision = data["decision"]
    comment = str(data.get("comment", "")).strip()
    require(decision in ("released", "blocked"), "Выберите решение.")
    require(decision != "blocked" or comment, "Укажите причину блокировки.")

    required_results_present = all(
        not spec["required"] or spec["value"] is not None for spec in test["parameters"]
    )
    require(
        test["status"] == "done" and required_results_present,
        "Завершите испытание и заполните обязательные параметры.",
    )
    target_id = test["raw_lot_id"] or test["batch_id"]
    other_tests = tests_for(db, test["kind"], target_id)
    require(
        not any(other["status"] == "open" for other in other_tests),
        "Есть незавершённое испытание этой партии.",
    )
    require(
        other_tests[0]["id"] == test["id"], "Примите решение по последнему испытанию."
    )
    require(
        not test["decisions"],
        "Решение уже принято. Для повторной оценки создайте испытание.",
    )
    require(
        decision != "released" or test["result"] == "pass",
        "Обнаружено несоответствие нормативам.",
    )

    if test["kind"] == "raw":
        update(db, "raw_lots", target_id, {"status": decision})
    elif test["kind"] == "finished":
        update_batch_decision(db, target_id, decision)

    insert(
        db,
        "lab_decisions",
        dict(test_id=test["id"], author_id=actor, decision=decision, comment=comment),
    )
    event = (
        "Лабораторная блокировка" if decision == "blocked" else "Лабораторный допуск"
    )
    audit(
        db, actor, event, "lab_tests", test["id"], comment, test["batch_id"], alert=True
    )


def update_batch_decision(db, batch_id, decision):
    batch = entity(db, "batches", batch_id)
    require(
        batch["status"] in ("quality", "blocked"),
        "Партия недоступна для итогового решения.",
    )
    status = "completed" if decision == "released" else "blocked"
    db.execute(
        "UPDATE batches SET status=%s, finished=CURRENT_TIMESTAMP WHERE id=%s",
        (status, batch_id),
    )
    if status == "completed":
        db.execute(
            """UPDATE orders SET status='completed'
               WHERE id=%s AND (
                   SELECT COALESCE(SUM(quantity), 0)
                   FROM batches
                   WHERE order_id=orders.id AND status='completed'
               ) >= orders.quantity""",
            (batch["order_id"],),
        )


def record_measurements(db, test, data, actor, *, final):
    require(test["status"] == "open", "Протокол завершён и доступен для просмотра.")
    values = data.get("values", {})
    require(isinstance(values, dict), "Укажите измерения испытания.")
    passed = True
    for spec in test["parameters"]:
        value = values.get(str(spec["id"]), spec["value"])
        actual = None if value in (None, "") else number(value)
        require(
            not final or not spec["required"] or actual is not None,
            f"Заполните параметр «{spec['name']}».",
        )
        if actual is not None and not spec["minimum"] <= actual <= spec["maximum"]:
            passed = False
        db.execute(
            "UPDATE lab_results SET value=%s WHERE spec_id=%s AND test_id=%s",
            (actual, spec["id"], test["id"]),
        )
    if final:
        db.execute(
            "UPDATE lab_tests SET status='done', result=%s, finished=CURRENT_TIMESTAMP WHERE id=%s",
            ("pass" if passed else "fail", test["id"]),
        )
    event = "Испытание завершено" if final else "Промежуточные результаты сохранены"
    audit(db, actor, event, "lab_tests", test["id"], batch_id=test["batch_id"])


def latest_readings(db, batch_id):
    if batch_id is None:
        equipment = rows(db, "SELECT * FROM equipment WHERE kind='Печь' ORDER BY id")
    else:
        batch = entity(db, "batches", batch_id)
        equipment = rows(
            db, "SELECT * FROM equipment WHERE line=%s ORDER BY id", (batch["line"],)
        )
    readings = []
    for machine in equipment:
        samples = rows(
            db,
            """SELECT * FROM telemetry
               WHERE equipment_id=%s AND (%s::integer IS NULL OR batch_id=%s)
               ORDER BY id DESC LIMIT 48""",
            (machine["id"], batch_id, batch_id),
        )
        readings.append({"equipment": machine, "samples": samples})
    return readings


REPORTS = {
    "batches": """SELECT b.code,p.name product,b.created,b.status,
         (EXISTS(SELECT 1 FROM incidents i WHERE i.batch_id=b.id) OR EXISTS(SELECT 1 FROM deviations d JOIN executions e ON e.id=d.execution_id WHERE e.batch_id=b.id)) deviation,
         (SELECT d.decision FROM lab_decisions d JOIN lab_tests t ON t.id=d.test_id WHERE t.batch_id=b.id AND t.kind='finished' ORDER BY d.id DESC LIMIT 1) decision
         FROM batches b JOIN orders o ON o.id=b.order_id JOIN products p ON p.id=o.product_id WHERE date(b.created) BETWEEN %s AND %s""",
    "deviations": """SELECT b.code batch,s.name step,p.name parameter,p.target,d.value,
         'warning' severity,d.comment,d.created FROM deviations d
         JOIN executions e ON e.id=d.execution_id JOIN batches b ON b.id=e.batch_id JOIN card_steps s ON s.id=e.step_id
         JOIN step_parameters p ON p.id=d.parameter_id WHERE date(d.created) BETWEEN %s AND %s""",
    "recipes": """SELECT p.name product,r.kind,r.version,COUNT(*) batches,SUM(b.quantity) quantity
         FROM batches b JOIN recipes r ON r.id=b.mass_recipe_id OR r.id=b.glaze_recipe_id
         JOIN products p ON p.id=r.product_id WHERE date(b.created) BETWEEN %s AND %s GROUP BY r.id,p.name""",
    "firing": """WITH period(start_date,end_date) AS (VALUES(%s::date,%s::date))
         SELECT b.code batch,t.zone,'Температура' parameter,t.temperature value,
         p.target,ROUND((t.temperature-p.target)::numeric,1)::double precision deviation,t.recorded created FROM telemetry t JOIN batches b ON b.id=t.batch_id
         LEFT JOIN card_steps s ON s.id=(SELECT ss.id FROM card_steps ss WHERE ss.card_id=b.card_id AND ss.kind='Обжиг' ORDER BY ss.position LIMIT 1)
         LEFT JOIN step_parameters p ON p.id=(SELECT pp.id FROM step_parameters pp WHERE pp.step_id=s.id AND pp.unit='°C' ORDER BY pp.id LIMIT 1)
         CROSS JOIN period WHERE date(t.recorded) BETWEEN start_date AND end_date
         UNION ALL
         SELECT b.code,'Цикл',p.name,v.value,p.target,ROUND((v.value-p.target)::numeric,1)::double precision,e.finished
         FROM step_values v JOIN executions e ON e.id=v.execution_id
         JOIN batches b ON b.id=e.batch_id JOIN card_steps s ON s.id=e.step_id
         JOIN step_parameters p ON p.id=v.parameter_id CROSS JOIN period
         WHERE s.kind='Обжиг' AND e.status='done' AND date(e.finished) BETWEEN start_date AND end_date
         ORDER BY created DESC""",
    "blocks": """SELECT COALESCE(b.code,l.code) batch,COALESCE(p.name,m.name) product,d.created,d.comment,u.name author
         FROM lab_decisions d JOIN lab_tests t ON t.id=d.test_id JOIN users u ON u.id=d.author_id
         LEFT JOIN batches b ON b.id=t.batch_id LEFT JOIN orders o ON o.id=b.order_id
         LEFT JOIN products p ON p.id=o.product_id LEFT JOIN raw_lots l ON l.id=t.raw_lot_id
         LEFT JOIN materials m ON m.id=l.material_id
         WHERE d.decision='blocked' AND date(d.created) BETWEEN %s AND %s""",
}


# Request and response models


LabKind = Literal["raw", "mass", "glaze", "finished"]
RecipeKind = Literal["mass", "glaze"]
RequiredFlag = Literal[0, 1]
Name = Annotated[str, InputField(min_length=1, max_length=255)]
Quantity = Annotated[FiniteFloat, InputField(gt=0)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    def as_data(self) -> dict:
        return self.model_dump(mode="json", exclude_unset=True)


class Login(Payload):
    login: Name
    password: Name


class PasswordChange(Payload):
    current: Name
    password: Annotated[str, InputField(min_length=8, max_length=255)]


class ProductInput(Payload):
    code: Name
    name: Name
    type: Name
    format: Name
    collection: Name
    surface: Name
    status: Literal["active", "archived"] = "active"


class MaterialInput(Payload):
    name: Name
    category: Name


class EquipmentInput(Payload):
    name: Name
    kind: Name
    line: Name
    status: Name = "ready"


class ProgramInput(Payload):
    equipment_id: PositiveInt
    name: Name
    temperature: FiniteFloat | None = None
    duration: Quantity | None = None
    pressure: Annotated[FiniteFloat, InputField(ge=0)] | None = None
    notes: str = ""


class OrderInput(Payload):
    code: Name
    product_id: PositiveInt
    quantity: PositiveInt
    due: date
    status: Literal["planned", "in_progress", "completed", "cancelled"] = "planned"


class RawLotInput(Payload):
    code: Name
    supplier_code: Name
    material_id: PositiveInt
    supplier: Name
    received: date
    quantity: Quantity
    unit: Name = "кг"
    location: Name


class RoleInput(Payload):
    code: Name
    name: Name


class UserInput(Payload):
    login: Name
    name: Name
    role_id: PositiveInt
    department_id: PositiveInt
    shift: Name | None = None
    password: Annotated[str, InputField(min_length=8, max_length=255)] | None = None


class DepartmentInput(Payload):
    name: Name


class RecipeItem(Payload):
    material_id: PositiveInt
    share: Annotated[FiniteFloat, InputField(gt=0, le=100)]
    tolerance: Annotated[FiniteFloat, InputField(ge=0)] = 0


class RecipeContent(Payload):
    notes: str = ""
    components: list[RecipeItem]


class RecipeInput(RecipeContent):
    product_id: PositiveInt
    kind: RecipeKind


class StepParameter(Payload):
    name: Name
    unit: Name
    target: FiniteFloat
    minimum: FiniteFloat
    maximum: FiniteFloat
    required: RequiredFlag = 1


class CardStep(Payload):
    kind: Name
    name: Name
    instructions: str = ""
    required: RequiredFlag = 1
    equipment_id: PositiveInt | None = None
    parameters: list[StepParameter] = InputField(default_factory=list)


class CardContent(Payload):
    name: Name
    steps: list[CardStep]


class CardInput(CardContent):
    product_id: PositiveInt


class BatchRawInput(Payload):
    raw_lot_id: PositiveInt
    quantity: Quantity


class BatchInput(Payload):
    order_id: PositiveInt
    code: Name
    line: Name
    quantity: PositiveInt
    raw: list[BatchRawInput] = InputField(default_factory=list)
    programs: list[PositiveInt] = InputField(default_factory=list)


class BatchProgramInput(Payload):
    program_id: PositiveInt


class Measurements(Payload):
    values: dict[str, FiniteFloat | None] = InputField(default_factory=dict)
    comment: str = ""


class IncidentInput(Payload):
    execution_id: PositiveInt | None = None
    severity: Literal["warning", "critical"]
    description: Name


class IncidentResolution(Payload):
    resolution: Name


class LabTestInput(Payload):
    kind: LabKind
    target: PositiveInt
    type: Name
    analyst_id: PositiveInt | None = None
    appointed: datetime | None = None
    priority: Name
    comment: str = ""
    spec_ids: list[PositiveInt] | None = None

    def as_data(self) -> dict:
        return self.model_dump(mode="json", exclude_none=True)


class LabDecision(Payload):
    decision: Literal["released", "blocked"]
    comment: str = ""


class TelemetryInput(Payload):
    equipment_id: PositiveInt
    batch_id: PositiveInt | None = None
    zone: Name
    temperature: FiniteFloat


class ErrorInfo(BaseModel):
    message: str
    details: list[dict[str, Any]] | None = None


class PageInfo(BaseModel):
    page: int
    page_size: int
    total: int


class Result(BaseModel):
    success: bool = True
    data: Any = None
    error: ErrorInfo | None = None
    meta: PageInfo | None = None


@dataclass
class Page:
    page: Annotated[int, Query(ge=1)] = 1
    page_size: Annotated[int, Query(ge=1, le=100)] = 25

    def result(self, items: list) -> Result:
        offset = (self.page - 1) * self.page_size
        return Result(
            data=items[offset : offset + self.page_size],
            meta=PageInfo(page=self.page, page_size=self.page_size, total=len(items)),
        )


def get_db(request: Request) -> Iterator[Database]:
    with Session(request.app.state.engine) as session:
        yield Database(session)


Store = Annotated[Database, Depends(get_db)]
Pagination = Annotated[Page, Depends()]
Token = Annotated[
    HTTPAuthorizationCredentials | None,
    Security(HTTPBearer(auto_error=False)),
]


@dataclass
class Identity:
    user: dict
    password_hash: str
    token: str

    @property
    def actor(self) -> int:
        return self.user["id"]

    def allow(self, *roles: str) -> None:
        require(
            self.user["role"] in roles, "У вашей роли нет доступа к этой операции.", 403
        )


def identify(db: Store, credentials: Token) -> Identity:
    require(credentials is not None, "Войдите в систему.", 401)
    token = credentials.credentials
    user, password_hash = authenticate(db, token)
    return Identity(user, password_hash, token)


@dataclass
class WriteContext:
    db: Database
    identity: Identity

    @property
    def actor(self) -> int:
        return self.identity.actor

    def allow(self, *roles: str) -> None:
        self.identity.allow(*roles)

    def done(self, value: Any) -> Result:
        self.db.session.commit()
        return Result(data=value)


def start_write(db: Store, credentials: Token) -> WriteContext:
    lock_writes(db)
    return WriteContext(db, identify(db, credentials))


Reader = Annotated[Identity, Depends(identify)]
Writer = Annotated[WriteContext, Depends(start_write)]


# Authentication routes


auth_router = APIRouter(tags=["Авторизация"])


@auth_router.get("/health")
def health(db: Store) -> Result:
    db.execute("SELECT 1")
    return Result(data={"status": "online"})


@auth_router.post("/login")
def login(payload: Login, db: Store) -> Result:
    lock_writes(db)
    result = login_user(db, payload.as_data())
    db.session.commit()
    return Result(data=result)


@auth_router.get("/me")
def profile(identity: Reader) -> Result:
    return Result(data=identity.user)


@auth_router.post("/logout")
def logout(ctx: Writer) -> Result:
    return ctx.done(logout_user(ctx.db, ctx.identity.token))


@auth_router.post("/password")
def change_password(payload: PasswordChange, ctx: Writer) -> Result:
    return ctx.done(
        change_user_password(
            ctx.db,
            ctx.actor,
            ctx.identity.token,
            ctx.identity.password_hash,
            payload.as_data(),
        )
    )


# Catalog routes


catalog_router = APIRouter(tags=["Справочники"])


def register_catalog(group, payload_type, write_roles, *, read_roles=()):
    """Expose the same CRUD semantics for each catalog with its own input schema."""
    path = f"/{group}"

    @catalog_router.get(path, name=f"list_{group}")
    def list_items(db: Store, identity: Reader, page: Pagination) -> Result:
        if read_roles:
            identity.allow(*read_roles)
        return page.result(catalog_list(db, group))

    @catalog_router.get(path + "/{key}", name=f"get_{group}")
    def get_item(key: PositiveInt, db: Store, identity: Reader) -> Result:
        if read_roles:
            identity.allow(*read_roles)
        return Result(data=catalog_detail(db, group, key))

    def store_item(ctx, key, payload):
        ctx.allow(*write_roles)
        fields = payload.model_dump(mode="json")
        if group == "users":
            return write_user(ctx.db, key, fields, ctx.actor)
        return write_catalog(ctx.db, group, key, fields, ctx.actor)

    @catalog_router.post(path, name=f"create_{group}", status_code=201)
    def create_item(payload: payload_type, ctx: Writer) -> Result:
        return ctx.done(store_item(ctx, None, payload))

    @catalog_router.put(path + "/{key}", name=f"replace_{group}")
    def replace_item(key: PositiveInt, payload: payload_type, ctx: Writer) -> Result:
        return ctx.done(store_item(ctx, key, payload))

    @catalog_router.delete(path + "/{key}", name=f"delete_{group}")
    def delete_item(key: PositiveInt, ctx: Writer) -> Result:
        ctx.allow(*write_roles)
        if group == "users":
            return ctx.done(delete_user(ctx.db, key, ctx.actor))
        return ctx.done(delete_catalog(ctx.db, group, key, ctx.actor))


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


@catalog_router.get("/lookups")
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


@catalog_router.get("/raw_lots/{key}/batches")
def trace_raw_lot(
    key: PositiveInt, db: Store, identity: Reader, page: Pagination
) -> Result:
    catalog_detail(db, "raw_lots", key)
    return page.result(
        rows(
            db,
            """SELECT b.id, b.code, b.status, r.quantity
               FROM batch_raw r JOIN batches b ON b.id=r.batch_id
               WHERE r.raw_lot_id=%s ORDER BY b.id DESC""",
            (key,),
        )
    )


# Standard routes


standards_router = APIRouter(tags=["Рецептуры и технологические карты"])


@standards_router.get("/recipes")
def list_recipes(db: Store, identity: Reader, page: Pagination) -> Result:
    identity.allow("technologist", "manager", "admin")
    return page.result(catalog_list(db, "recipes"))


@standards_router.get("/recipes/{key}")
def get_recipe(key: PositiveInt, db: Store, identity: Reader) -> Result:
    identity.allow("technologist", "manager", "admin")
    return Result(data=recipe_detail(db, key))


@standards_router.post("/recipes", status_code=201)
def create_recipe(payload: RecipeInput, ctx: Writer) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(recipe_write(ctx.db, None, payload.as_data(), ctx.actor))


@standards_router.put("/recipes/{key}")
def replace_recipe(key: PositiveInt, payload: RecipeContent, ctx: Writer) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(recipe_write(ctx.db, key, payload.as_data(), ctx.actor))


@standards_router.post("/recipes/{key}/{action}")
def transition_recipe(
    key: PositiveInt,
    action: Literal["review", "approve", "archive", "rework"],
    ctx: Writer,
) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(publish(ctx.db, "recipes", key, action, ctx.actor))


@standards_router.get("/tech_cards")
def list_cards(db: Store, identity: Reader, page: Pagination) -> Result:
    identity.allow("technologist", "manager", "admin")
    return page.result(catalog_list(db, "tech_cards"))


@standards_router.get("/tech_cards/{key}")
def get_card(key: PositiveInt, db: Store, identity: Reader) -> Result:
    identity.allow("technologist", "manager", "admin")
    return Result(data=card_detail(db, key))


@standards_router.post("/tech_cards", status_code=201)
def create_card(payload: CardInput, ctx: Writer) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(card_write(ctx.db, None, payload.as_data(), ctx.actor))


@standards_router.put("/tech_cards/{key}")
def replace_card(key: PositiveInt, payload: CardContent, ctx: Writer) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(card_write(ctx.db, key, payload.as_data(), ctx.actor))


@standards_router.post("/tech_cards/{key}/{action}")
def transition_card(
    key: PositiveInt, action: Literal["approve", "archive"], ctx: Writer
) -> Result:
    ctx.allow("technologist", "admin")
    return ctx.done(publish(ctx.db, "tech_cards", key, action, ctx.actor))


# Production routes


production_router = APIRouter(tags=["Производство"])


@production_router.get("/batches")
def list_batches(
    db: Store, identity: Reader, page: Pagination, active: bool = False
) -> Result:
    return page.result(find_batches(db, active))


@production_router.get("/batches/{key}")
def get_batch(key: PositiveInt, db: Store, identity: Reader) -> Result:
    return Result(data=batch_detail(db, key))


@production_router.post("/batches", status_code=201)
def create_batch(payload: BatchInput, ctx: Writer) -> Result:
    ctx.allow(*TECH)
    return ctx.done(create_production_batch(ctx.db, payload.as_data(), ctx.actor))


@production_router.post("/batches/{key}/launch")
def launch_batch(key: PositiveInt, ctx: Writer) -> Result:
    ctx.allow(*TECH)
    return ctx.done(launch_production_batch(ctx.db, key, ctx.actor))


def ensure_planned(key, ctx):
    ctx.allow(*TECH)
    status = entity(ctx.db, "batches", key)["status"]
    require(status == "planned", "Состав можно менять до запуска партии.")


def save_composition(key, ctx):
    audit(
        ctx.db, ctx.actor, "Обновлена комплектация партии", "batches", key, batch_id=key
    )
    return ctx.done(batch_detail(ctx.db, key))


@production_router.post("/batches/{key}/raw")
def attach_raw_lot(key: PositiveInt, payload: BatchRawInput, ctx: Writer) -> Result:
    ensure_planned(key, ctx)
    add_raw(ctx.db, key, payload.as_data())
    return save_composition(key, ctx)


@production_router.post("/batches/{key}/program")
def attach_program(key: PositiveInt, payload: BatchProgramInput, ctx: Writer) -> Result:
    ensure_planned(key, ctx)
    add_program(ctx.db, key, payload.program_id)
    return save_composition(key, ctx)


@production_router.post("/batches/{batch_id}/steps/{execution_id}/{action}")
def change_step(
    batch_id: PositiveInt,
    execution_id: PositiveInt,
    action: Literal["start", "save", "finish", "skip"],
    ctx: Writer,
    payload: Measurements | None = None,
) -> Result:
    ctx.allow("operator")
    fields = payload.as_data() if payload else {}
    return ctx.done(run_step(ctx.db, batch_id, execution_id, action, fields, ctx.actor))


@production_router.post("/batches/{key}/incident", status_code=201)
def report_incident(key: PositiveInt, payload: IncidentInput, ctx: Writer) -> Result:
    ctx.allow("operator", "technologist")
    return ctx.done(create_incident(ctx.db, key, payload.as_data(), ctx.actor))


@production_router.get("/incidents")
def list_incidents(db: Store, identity: Reader, page: Pagination) -> Result:
    return page.result(catalog_list(db, "incidents"))


@production_router.get("/incidents/{key}")
def get_incident(key: PositiveInt, db: Store, identity: Reader) -> Result:
    return Result(data=catalog_detail(db, "incidents", key))


@production_router.post("/incidents/{key}/resolve")
def resolve_incident(
    key: PositiveInt, payload: IncidentResolution, ctx: Writer
) -> Result:
    ctx.allow(*TECH)
    return ctx.done(close_incident(ctx.db, key, payload.as_data(), ctx.actor))


# Laboratory routes


lab_router = APIRouter(prefix="/lab", tags=["Лаборатория"])
LAB_READ = ("lab", "technologist", "manager", "admin")


@lab_router.get("/queue/{kind}")
def queue(kind: LabKind, db: Store, identity: Reader, page: Pagination) -> Result:
    identity.allow(*LAB_READ)
    return page.result(lab_queue(db, kind))


@lab_router.get("/specs/{kind}")
def specifications(
    kind: LabKind, db: Store, identity: Reader, page: Pagination
) -> Result:
    identity.allow(*LAB_READ)
    return page.result(lab_specifications(db, kind))


@lab_router.get("/targets/{kind}/{key}")
def target(kind: LabKind, key: PositiveInt, db: Store, identity: Reader) -> Result:
    identity.allow(*LAB_READ)
    return Result(data=target_detail(db, kind, key))


@lab_router.get("/protocols")
def list_protocols(db: Store, identity: Reader, page: Pagination) -> Result:
    identity.allow(*LAB_READ)
    return page.result(protocols(db))


@lab_router.get("/tests/{key}")
def get_test(key: PositiveInt, db: Store, identity: Reader) -> Result:
    identity.allow(*LAB_READ)
    return Result(data=test_detail(db, key))


@lab_router.post("/tests", status_code=201)
def create_test(payload: LabTestInput, ctx: Writer) -> Result:
    ctx.allow("lab")
    return ctx.done(create_lab_test(ctx.db, payload.as_data(), ctx.actor))


@lab_router.post("/tests/{key}/decide")
def decide_test(key: PositiveInt, payload: LabDecision, ctx: Writer) -> Result:
    ctx.allow("lab")
    return ctx.done(lab_action(ctx.db, key, "decide", payload.as_data(), ctx.actor))


@lab_router.post("/tests/{key}/{action}")
def measure_test(
    key: PositiveInt,
    action: Literal["save", "finish"],
    payload: Measurements,
    ctx: Writer,
) -> Result:
    ctx.allow("lab")
    return ctx.done(lab_action(ctx.db, key, action, payload.as_data(), ctx.actor))


# Monitoring routes


monitoring_router = APIRouter(tags=["Мониторинг"])


@monitoring_router.get("/events")
def events(
    db: Store, identity: Reader, page: Pagination, batch: PositiveInt | None = None
) -> Result:
    return page.result(list_events(db, batch))


@monitoring_router.get("/notifications")
def notifications(db: Store, identity: Reader, page: Pagination) -> Result:
    data = rows(
        db,
        """SELECT n.id, n.read_at, e.action, e.detail, e.batch_id, e.created
           FROM notifications n JOIN events e ON e.id=n.event_id
           WHERE n.user_id=%s ORDER BY n.id DESC""",
        (identity.actor,),
    )
    return page.result(data)


@monitoring_router.post("/notifications/{key}/read")
def read_notification(key: PositiveInt, ctx: Writer) -> Result:
    result = ctx.db.execute(
        """UPDATE notifications SET read_at=COALESCE(read_at, CURRENT_TIMESTAMP)
           WHERE id=%s AND user_id=%s RETURNING id""",
        (key, ctx.actor),
    )
    require(result.fetchone(), "Уведомление не найдено.", 404)
    return ctx.done({"id": key})


@monitoring_router.get("/telemetry")
def equipment_telemetry(
    db: Store, identity: Reader, page: Pagination, batch: PositiveInt | None = None
) -> Result:
    return page.result(latest_readings(db, batch))


@monitoring_router.post("/telemetry", status_code=201)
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


@monitoring_router.get("/reports/{name}")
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


# FastAPI application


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


for router in (
    auth_router,
    catalog_router,
    standards_router,
    production_router,
    lab_router,
    monitoring_router,
):
    app.include_router(router, prefix="/api")


# Demonstration data


def seed(db, password):
    if db.execute("SELECT 1 FROM roles LIMIT 1").fetchone():
        return

    users, products, materials, raw_lots, lines = seed_reference_data(db, password)
    for lot_id in raw_lots[:4]:
        qualify_lot(db, users["lab"], "raw", lot_id)
    qualify_lot(db, users["lab"], "raw", raw_lots[4], "blocked")
    orders = seed_production_standards(
        db, users["technologist"], products, materials, lines
    )
    seed_production_examples(db, users, raw_lots, lines, orders)


def seed_reference_data(db, password):
    departments = [
        insert(db, "departments", {"name": name})
        for name in (
            "Технологический отдел",
            "Производственный цех",
            "Лаборатория",
            "ИТ-служба",
        )
    ]
    users = {}
    for role, label, login, name, department in (
        ("technologist", "Технолог", "tech", "Анна Соколова", 1),
        ("operator", "Оператор линии", "operator", "Илья Орлов", 2),
        ("lab", "Лаборант", "lab", "Мария Белова", 3),
        ("admin", "Администратор", "admin", "Алексей Волков", 4),
        ("manager", "Мастер смены", "master", "Денис Власов", 2),
    ):
        role_id = insert(db, "roles", dict(code=role, name=label))
        users[role] = insert(
            db,
            "users",
            dict(
                login=login,
                password_hash=hash_password(password),
                name=name,
                role_id=role_id,
                department_id=departments[department - 1],
                shift="Смена А" if department == 2 else None,
            ),
        )
    products = (
        ("CL-6060", "Сланец графит", "Керамогранит", "600 × 600", "Сланец", "Матовая"),
        (
            "SA-3060",
            "Песчаник светлый",
            "Глазурованная плитка",
            "300 × 600",
            "Песчаник",
            "Сатиновая",
        ),
    )
    product_ids = [
        insert(
            db,
            "products",
            dict(
                code=code,
                name=name,
                type=kind,
                format=size,
                collection=collection,
                surface=surface,
            ),
        )
        for code, name, kind, size, collection, surface in products
    ]
    materials = (
        ("Глина ПЛ-1", "Глина"),
        ("Каолин КА-2", "Каолин"),
        ("Фритта ФР-12", "Фритта"),
        ("Пигмент ПГ-4", "Пигмент"),
    )
    material_ids = [
        insert(db, "materials", {"name": name, "category": category})
        for name, category in materials
    ]
    raw_lots = []
    for i, material in enumerate((1, 2, 3, 4, 1, 2), 1):
        lot_id = insert(
            db,
            "raw_lots",
            dict(
                code=f"СЫР-{260 + i}",
                supplier_code=f"SUP-{421 + i}",
                material_id=material_ids[material - 1],
                supplier="УралМинерал" if material < 3 else "КерамСырьё",
                received=(date.today() - timedelta(days=7 - i)).isoformat(),
                quantity=1000 + 150 * i,
                location=f"Склад А / {i}",
            ),
        )
        raw_lots.append(lot_id)
    lines = []
    for line in (1, 2):
        equipment = []
        programs = []
        for name in ("Пресс", "Сушилка", "Печь"):
            equipment_id = insert(
                db,
                "equipment",
                dict(name=f"{name} {line:02}", kind=name, line=f"Линия {line:02}"),
            )
            equipment.append(equipment_id)
            program_id = insert(
                db,
                "equipment_programs",
                dict(
                    equipment_id=equipment_id,
                    name=f"{name} · профиль {line:02}",
                    temperature={"Пресс": None, "Сушилка": 175, "Печь": 1120}[name],
                    duration={"Пресс": 4, "Сушилка": 45, "Печь": 38}[name],
                    pressure=320 if name == "Пресс" else None,
                ),
            )
            programs.append(program_id)
        lines.append((f"Линия {line:02}", equipment, programs))
    for kind, name, unit, low, high in (
        ("raw", "Влажность", "%", 3, 8),
        ("raw", "Остаток на сите", "%", 0, 2),
        ("mass", "Влажность массы", "%", 5, 7),
        ("mass", "Плотность", "г/см³", 1.65, 1.95),
        ("glaze", "Вязкость", "с", 23, 33),
        ("glaze", "Плотность", "г/см³", 1.45, 1.7),
        ("finished", "Водопоглощение", "%", 0, 0.5),
        ("finished", "Отклонение размера", "мм", -0.5, 0.5),
        ("finished", "Прочность", "МПа", 32, 65),
    ):
        insert(
            db,
            "lab_specs",
            dict(kind=kind, name=name, unit=unit, minimum=low, maximum=high),
        )

    return users, product_ids, material_ids, raw_lots, lines


def seed_production_standards(db, technologist, products, materials, lines):
    orders = []
    for p, (product_id, (_, equipment_ids, _)) in enumerate(zip(products, lines), 1):
        mass_share = 65 if p == 1 else 60
        for kind, component_ids, share in (
            ("mass", materials[:2], mass_share),
            ("glaze", materials[2:], 90),
        ):
            recipe = recipe_write(
                db,
                None,
                dict(
                    product_id=product_id,
                    kind=kind,
                    notes="Демонстрационная рецептура",
                    components=[
                        dict(material_id=material_id, share=percent, tolerance=1)
                        for material_id, percent in zip(
                            component_ids, (share, 100 - share)
                        )
                    ],
                ),
                technologist,
            )
            publish(db, "recipes", recipe["id"], "approve", technologist)
        steps = [
            (
                "Смешивание",
                "Подготовка массы",
                "Проверьте допуск сырья. Загрузите компоненты по порядку рецептуры. Снимите показание влажности.",
                None,
                [parameter("Влажность", "%", 6, 5, 7)],
            ),
            (
                "Формование",
                "Прессование",
                "Установите матрицу нужного формата и запишите рабочее давление пресса.",
                1,
                [parameter("Давление", "бар", 320, 300, 340)],
            ),
            (
                "Сушка",
                "Сушка плитки",
                "Проверьте температуру сушилки и остаточную влажность заготовки.",
                2,
                [
                    parameter("Температура", "°C", 175, 165, 185),
                    parameter("Влажность", "%", 1, 0, 2),
                ],
            ),
            (
                "Глазурование",
                "Нанесение глазури",
                "Проверьте вязкость глазури и равномерность покрытия.",
                None,
                [parameter("Вязкость", "с", 28, 23, 33)],
            ),
            (
                "Обжиг",
                "Обжиг плитки",
                "Проверьте температуру в зонах печи и длительность цикла. Зафиксируйте фактические значения.",
                3,
                [
                    parameter("Температура", "°C", 1120, 1100, 1140),
                    parameter("Длительность", "мин", 38, 34, 42),
                ],
            ),
            (
                "Контроль",
                "Осмотр перед лабораторией",
                "Осмотрите контрольную выборку. После завершения партия поступит в лабораторию.",
                None,
                [
                    parameter(
                        "Размер образца",
                        "мм",
                        600 if p == 1 else 300,
                        599.5 if p == 1 else 299.5,
                        600.5 if p == 1 else 300.5,
                    )
                ],
            ),
        ]
        card = card_write(
            db,
            None,
            dict(
                product_id=product_id,
                name="Маршрут производства плитки",
                steps=[
                    dict(
                        kind=kind,
                        name=name,
                        instructions=instructions,
                        equipment_id=equipment_ids[equipment - 1]
                        if equipment
                        else None,
                        parameters=parameters,
                    )
                    for kind, name, instructions, equipment, parameters in steps
                ],
            ),
            technologist,
        )
        publish(db, "tech_cards", card["id"], "approve", technologist)
        order_id = insert(
            db,
            "orders",
            dict(
                code=f"ЗК-{2026 + p}",
                product_id=product_id,
                quantity=6000,
                due=(date.today() + timedelta(days=4 + p)).isoformat(),
                author_id=technologist,
            ),
        )
        orders.append(order_id)
    return orders


def seed_production_examples(db, users, raw_lots, lines, orders):
    def example(code, line_index, steps, deviations=()):
        line, _, programs = lines[line_index]
        return seed_batch(
            db,
            users,
            code,
            orders[line_index],
            line,
            programs,
            raw_lots,
            steps,
            deviations,
        )

    complete = example("ПР-26041", 1, 6)
    qualify_lot(db, users["lab"], "finished", complete)
    example("ПР-26042", 0, 6, deviations=(1, 2))
    intermediate = example("ПР-26043", 1, 1)
    qualify_lot(db, users["lab"], "mass", intermediate)
    firing = example("ПР-26044", 0, 4)
    qualify_lot(db, users["lab"], "glaze", firing)
    example("ПР-26045", 1, None)
    failed = example("ПР-26046", 0, 6)
    qualify_lot(db, users["lab"], "finished", failed, "blocked")
    first = rows(
        db,
        "SELECT id FROM executions WHERE batch_id=%s AND status='running'",
        (firing,),
    )[0]["id"]
    incident = insert(
        db,
        "incidents",
        dict(
            batch_id=firing,
            execution_id=first,
            author_id=users["operator"],
            severity="warning",
            description="Проверить показание датчика во второй зоне печи.",
        ),
    )
    audit(
        db,
        users["operator"],
        "Предупреждение",
        "incidents",
        incident,
        "Проверить датчик зоны 2",
        firing,
        alert=True,
    )
    for tick in range(12):
        for zone in range(1, 4):
            db.execute(
                """INSERT INTO telemetry(equipment_id,batch_id,zone,temperature,recorded)
                VALUES(%s,%s,%s,%s,CURRENT_TIMESTAMP - %s * INTERVAL '1 second')""",
                (
                    lines[0][1][2],
                    firing,
                    f"Зона {zone}",
                    1110 + zone * 4 + (tick % 5 - 2) * 1.2,
                    (12 - tick) * 5,
                ),
            )


def qualify_lot(db, analyst, kind, key, decision="released"):
    candidate = create_lab_test(
        db, dict(kind=kind, target=key, type="Основное", priority="Обычный"), analyst
    )
    values = {
        str(p["id"]): (p["minimum"] + p["maximum"]) / 2 for p in candidate["parameters"]
    }
    if decision == "blocked":
        p = candidate["parameters"][0]
        values[str(p["id"])] = p["maximum"] + 1
    lab_action(db, candidate["id"], "finish", {"values": values}, analyst)
    lab_action(
        db,
        candidate["id"],
        "decide",
        {
            "decision": decision,
            "comment": "Обнаружено отклонение от лабораторного допуска"
            if decision == "blocked"
            else "",
        },
        analyst,
    )


def parameter(name, unit, target, minimum, maximum):
    return dict(name=name, unit=unit, target=target, minimum=minimum, maximum=maximum)


def seed_batch(db, users, code, order_id, line, programs, raw_lots, steps, deviations):
    materials = [
        {"raw_lot_id": lot_id, "quantity": quantity}
        for lot_id, quantity in zip(raw_lots, (90, 40, 22, 4))
    ]
    row = create_production_batch(
        db,
        dict(
            code=code,
            order_id=order_id,
            line=line,
            quantity=1200,
            raw=materials,
            programs=programs,
        ),
        users["technologist"],
    )
    batch_id = row["id"]
    if steps is None:
        return batch_id
    launch_production_batch(db, batch_id, users["technologist"])
    for position, step in enumerate(row["steps"]):
        if position > steps:
            break
        run_step(db, batch_id, step["id"], "start", {}, users["operator"])
        if position < steps:
            values = {str(param["id"]): param["target"] for param in step["parameters"]}
            measurements = {"values": values}
            if position in deviations:
                parameter = step["parameters"][0]
                values[str(parameter["id"])] = parameter["maximum"] + 1
                measurements["comment"] = "Зафиксирован выход за пределы допуска."
            run_step(
                db, batch_id, step["id"], "finish", measurements, users["operator"]
            )
    return batch_id


def seed_database() -> None:
    password = setting("DEMO_PASSWORD") or ""
    if len(password) < 8:
        raise SystemExit(
            "Укажите DEMO_PASSWORD длиной от 8 символов в .env или в переменных окружения."
        )
    engine = create_engine(database_url())
    try:
        with Session(engine) as session:
            db = Database(session)
            lock_writes(db)
            seed(db, password)
            session.commit()
    finally:
        engine.dispose()
    print("Демонстрационные данные готовы.")


# Local launch


HOST = "127.0.0.1"
PORT = 8000
BASE_URL = f"http://{HOST}:{PORT}"
SWAGGER_URL = f"{BASE_URL}/docs"


def api_ready() -> bool:
    try:
        with urlopen(f"{BASE_URL}/api/health", timeout=1) as response:
            result = json.load(response)
    except (OSError, ValueError):
        return False

    return isinstance(result, dict) and result.get("data") == {"status": "online"}


def start_local_postgres() -> None:
    url = database_url()
    local_app_data = os.environ.get("LOCALAPPDATA")
    if (
        not local_app_data
        or url.host not in ("127.0.0.1", "localhost")
        or url.port != 55445
    ):
        return

    local_installation = Path(local_app_data) / "CeramikaTechnical"
    data_directory = local_installation / "postgres"
    if not (data_directory / "PG_VERSION").is_file():
        return

    pg_ctl = shutil.which("pg_ctl.exe")
    if pg_ctl is None:
        installed = Path("D:/PostgreSQL/18/bin/pg_ctl.exe")
        if not installed.is_file():
            raise RuntimeError(
                "Укажите папку bin PostgreSQL в PATH, чтобы запустить локальную базу."
            )
        pg_ctl = str(installed)

    status = subprocess.run(
        [pg_ctl, "-D", str(data_directory), "status"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if status.returncode != 0:
        subprocess.run(
            [
                pg_ctl,
                "-D",
                str(data_directory),
                "-l",
                str(local_installation / "postgres.log"),
                "-w",
                "-t",
                "20",
                "start",
            ],
            check=True,
        )


def show_swagger() -> None:
    print(f"Swagger: {SWAGGER_URL}", flush=True)
    webbrowser.open(SWAGGER_URL)


def launch() -> int:
    if api_ready():
        show_swagger()
        return 0

    try:
        start_local_postgres()
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=PROJECT_ROOT,
            check=True,
        )
    except (RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, subprocess.CalledProcessError):
        print(
            "Проверьте запуск PostgreSQL и параметры подключения в .env.",
            file=sys.stderr,
        )
        return 1

    # A previous Uvicorn process may become available when PostgreSQL starts.
    if api_ready():
        show_swagger()
        return 0

    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            HOST,
            "--port",
            str(PORT),
        ],
        cwd=PROJECT_ROOT,
    )
    try:
        deadline = time.monotonic() + 20
        while server.poll() is None and time.monotonic() < deadline:
            if api_ready():
                show_swagger()
                return server.wait()
            time.sleep(0.25)

        print(
            f"Uvicorn не запустился на порту {PORT}. Проверьте сообщения выше.",
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        if server.poll() is None:
            server.terminate()
            server.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description="Ceramika production API")
    parser.add_argument("action", choices=("serve", "seed"), nargs="?", default="serve")
    action = parser.parse_args().action
    if action == "seed":
        seed_database()
        return 0
    return launch()


if __name__ == "__main__":
    raise SystemExit(main())
