"""SQLModel tables for quality."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Column,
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
        sa_column=Column(Integer, nullable=False, server_default=text("1")),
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
            postgresql_where=text("(status = 'open'::text)"),
        ),
        Index(
            "one_raw_test",
            "raw_lot_id",
            unique=True,
            postgresql_where=text("(status = 'open'::text)"),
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
            server_default=text("CURRENT_TIMESTAMP"),
        ),
    )
    created: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=text("CURRENT_TIMESTAMP"),
        ),
    )
    priority: str = Field(sa_column=Column(Text, nullable=False))
    comment: str | None = Field(
        default=None, sa_column=Column(Text, nullable=False, server_default=text("''"))
    )
    status: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=text("'open'")),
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


class LabDecision(SQLModel, table=True):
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
        default=None, sa_column=Column(Text, nullable=False, server_default=text("''"))
    )
    created: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=text("CURRENT_TIMESTAMP"),
        ),
    )
