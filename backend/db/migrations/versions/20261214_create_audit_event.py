"""Create the append-oriented audit table and PostgreSQL grants."""

import sqlalchemy as sa
from alembic import op

revision = "20261214_audit_event"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create audit storage and grant only the required write columns."""
    op.create_table(
        "audit_event",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.String(128), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target_id", sa.String(128), nullable=False),
        sa.Column(
            "occurred_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_audit_event"),
        sa.CheckConstraint(
            "outcome IN ('succeeded', 'failed')",
            name=op.f("ck_audit_event_outcome"),
        ),
    )
    if op.get_context().dialect.name == "postgresql":
        op.execute(
            "REVOKE ALL ON TABLE public.audit_event "
            "FROM PUBLIC, zepplin_service, zepplin_operator"
        )
        op.execute(
            "GRANT INSERT (id, actor_id, action, target_id, outcome) "
            "ON TABLE public.audit_event TO zepplin_service, zepplin_operator"
        )


def downgrade() -> None:
    """Remove the audit table and its grants."""
    op.drop_table("audit_event")
