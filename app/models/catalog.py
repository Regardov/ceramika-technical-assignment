"""SQLModel tables for catalog."""

from datetime import date

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    Double,
    ForeignKey,
    Identity,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlmodel import Field, SQLModel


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
        sa_column=Column(Text, nullable=False, server_default=text("'active'")),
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
        sa_column=Column(Text, nullable=False, server_default=text("'кг'")),
    )
    location: str = Field(sa_column=Column(Text, nullable=False))
    status: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=False, server_default=text("'pending'")),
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
        sa_column=Column(Text, nullable=False, server_default=text("'ready'")),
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
        default=None, sa_column=Column(Text, nullable=False, server_default=text("''"))
    )
