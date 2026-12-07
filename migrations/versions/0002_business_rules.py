"""Protect production invariants with PostgreSQL triggers."""

from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SQL_DIRECTORY = Path(__file__).resolve().parents[1] / "sql"


def run_ddl(filename: str) -> None:
    statement = (SQL_DIRECTORY / filename).read_text(encoding="utf-8").strip()
    if op.get_context().as_sql:
        op.execute(statement)
    else:
        op.get_bind().exec_driver_sql(statement)


def upgrade() -> None:
    run_ddl("0002_upgrade.sql")


def downgrade() -> None:
    run_ddl("0002_downgrade.sql")
