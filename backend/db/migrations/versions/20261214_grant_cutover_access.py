"""Grant the cutover operator legacy-only request access."""

from alembic import op

revision = "20261214_cutover_access"
down_revision = "20261214_import_lineage"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Allow legacy inserts and note-free reads, without decisions."""
    if op.get_context().dialect.name != "postgresql":
        return
    op.execute(
        "GRANT SELECT (id, employee_id, leave_type_id, start_date, end_date, "
        "status, source), INSERT (id, employee_id, leave_type_id, start_date, "
        "end_date, note, status, source) "
        "ON leave_requests TO zepplin_operator"
    )
    op.execute("ALTER TABLE leave_requests ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY leave_requests_service ON leave_requests "
        "TO zepplin_service USING (true) WITH CHECK (true)"
    )
    op.execute(
        "CREATE POLICY leave_requests_cutover_read ON leave_requests "
        "FOR SELECT TO zepplin_operator USING (source = 'legacy')"
    )
    op.execute(
        "CREATE POLICY leave_requests_cutover_insert ON leave_requests "
        "FOR INSERT TO zepplin_operator "
        "WITH CHECK (source = 'legacy' AND status IN ('Pending', 'Approved'))"
    )


def downgrade() -> None:
    """Restore the previous permissions without modifying imported data."""
    if op.get_context().dialect.name != "postgresql":
        return
    op.execute("ALTER TABLE leave_requests DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY leave_requests_cutover_insert ON leave_requests")
    op.execute("DROP POLICY leave_requests_cutover_read ON leave_requests")
    op.execute("DROP POLICY leave_requests_service ON leave_requests")
    op.execute(
        "REVOKE SELECT (id, employee_id, leave_type_id, start_date, end_date, "
        "status, source), INSERT (id, employee_id, leave_type_id, start_date, "
        "end_date, note, status, source) "
        "ON leave_requests FROM zepplin_operator"
    )
