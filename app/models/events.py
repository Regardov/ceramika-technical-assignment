"""SQLModel tables for events."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Column,
    Double,
    ForeignKey,
    Identity,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlmodel import Field, SQLModel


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
        sa_column=Column(Text, nullable=False, server_default=text("'open'")),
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
            server_default=text("CURRENT_TIMESTAMP"),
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
            server_default=text("CURRENT_TIMESTAMP"),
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
