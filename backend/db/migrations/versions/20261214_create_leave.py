"""Create the leave catalog and shared request lifecycle storage."""

from pathlib import Path

from alembic import op

revision = "20261214_leave"
down_revision = "20261214_accounts"
branch_labels = None
depends_on = None

_SQLITE_DATE_MARKER = "/* sqlite_calendar_date_constraint */"


def upgrade() -> None:
    """Install leave storage with narrow PostgreSQL service grants."""
    path = Path(__file__).resolve().parents[1] / "003_leave.sql"
    schema = path.read_text(encoding="utf-8")
    dialect = op.get_context().dialect.name
    if dialect == "sqlite":
        if schema.count(_SQLITE_DATE_MARKER) != 1:
            raise RuntimeError("Expected exactly one SQLite date marker.")
        schema = schema.replace(" UUID ", " CHAR(32) ").replace(
            _SQLITE_DATE_MARKER,
            "CONSTRAINT ck_leave_requests_sqlite_calendar_dates CHECK ("
            "date(start_date, '+0 days') IS start_date "
            "AND date(end_date, '+0 days') IS end_date),",
        )
    for statement in schema.split(";"):
        if statement.strip():
            op.execute(statement)

    if dialect == "postgresql":
        op.execute(
            "REVOKE ALL ON TABLE leave_types, leave_requests "
            "FROM PUBLIC, zepplin_service, zepplin_operator"
        )
        op.execute("GRANT SELECT ON leave_types TO zepplin_service")
        op.execute(
            "GRANT SELECT, "
            "INSERT (id, employee_id, leave_type_id, start_date, end_date, "
            "note), UPDATE (status, updated_at) "
            "ON leave_requests TO zepplin_service"
        )


def downgrade() -> None:
    """Drop request storage before its catalog reference."""
    op.drop_table("leave_requests")
    op.drop_table("leave_types")
