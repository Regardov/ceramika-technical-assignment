"""SQLModel tables for standards."""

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
            postgresql_where=text("(status = 'active'::text)"),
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
        sa_column=Column(Text, nullable=False, server_default=text("'draft'")),
    )
    author_id: int = Field(
        sa_column=Column(Integer, ForeignKey("users.id"), nullable=False)
    )
    created: datetime | None = Field(
        default=None,
        sa_column=Column(
            TIMESTAMP(precision=0),
            nullable=False,
            server_default=text("CURRENT_TIMESTAMP"),
        ),
    )
    notes: str | None = Field(
        default=None, sa_column=Column(Text, nullable=False, server_default=text("''"))
    )


class RecipeItem(SQLModel, table=True):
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
        default=None, sa_column=Column(Double, nullable=False, server_default=text("0"))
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
            postgresql_where=text("(status = 'active'::text)"),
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
        sa_column=Column(Text, nullable=False, server_default=text("'draft'")),
    )
    name: str = Field(sa_column=Column(Text, nullable=False))


class CardStep(SQLModel, table=True):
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


class StepParameter(SQLModel, table=True):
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
