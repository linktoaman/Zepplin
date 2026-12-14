"""Create account, setup token, session, and rate limit storage."""

from pathlib import Path

from alembic import op

revision = "20261214_accounts"
down_revision = "20261214_audit_event"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Install the account schema and narrow service grants."""
    path = Path(__file__).resolve().parents[1] / "002_accounts.sql"
    schema = path.read_text(encoding="utf-8")
    if op.get_context().dialect.name == "sqlite":
        schema = schema.replace(" UUID ", " CHAR(32) ")
    for statement in schema.split(";"):
        if statement.strip():
            op.execute(statement)

    if op.get_context().dialect.name == "postgresql":
        op.execute(
            "REVOKE ALL ON TABLE account, password_setup_token, auth_session, "
            "auth_rate_limit FROM PUBLIC, zepplin_service, zepplin_operator"
        )
        op.execute(
            "GRANT SELECT, INSERT (id, employee_identifier, display_name), "
            "UPDATE (active, password_hash) ON account TO zepplin_service"
        )
        op.execute(
            "GRANT SELECT, INSERT, DELETE ON password_setup_token, "
            "auth_session TO zepplin_service"
        )
        op.execute(
            "GRANT SELECT, INSERT, UPDATE ON auth_rate_limit "
            "TO zepplin_service"
        )


def downgrade() -> None:
    """Drop authentication storage before its account references."""
    op.drop_table("auth_rate_limit")
    op.drop_table("auth_session")
    op.drop_table("password_setup_token")
    op.drop_table("account")
