"""SQLModel tables for production."""

from datetime import date, datetime

from sqlalchemy import (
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
    text,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlmodel import Field, SQLModel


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
        sa_column=Column(Text, nullable=False, server_default=text("'planned'")),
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
        sa_column=Column(Text, nullable=False, server_default=text("'planned'")),
    )
    created: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=text("CURRENT_TIMESTAMP"),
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
            postgresql_where=text(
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
        sa_column=Column(Text, nullable=False, server_default=text("'pending'")),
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
        default=None, sa_column=Column(Text, nullable=False, server_default=text("''"))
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
            server_default=text("CURRENT_TIMESTAMP"),
        ),
    )
