"""Install append-only source lineage for legacy requests."""

from pathlib import Path

from alembic import op

revision = "20261214_import_lineage"
down_revision = "20261214_leave"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the lineage table and enforce immutability in each dialect."""
    path = Path(__file__).resolve().parents[1] / "004_import_lineage.sql"
    schema = path.read_text(encoding="utf-8")
    dialect = op.get_context().dialect.name
    if dialect == "sqlite":
        schema = schema.replace(" UUID ", " CHAR(32) ")
    op.execute(schema)
    if dialect == "sqlite":
        op.execute("""
            CREATE TRIGGER import_lineage_no_update
            BEFORE UPDATE ON import_lineage
            BEGIN SELECT RAISE(ABORT, 'Import lineage is immutable'); END
        """)
        op.execute("""
            CREATE TRIGGER import_lineage_no_delete
            BEFORE DELETE ON import_lineage
            BEGIN SELECT RAISE(ABORT, 'Import lineage is immutable'); END
        """)
        op.execute("""
            CREATE TRIGGER import_lineage_no_replace
            BEFORE INSERT ON import_lineage
            WHEN EXISTS (
                SELECT 1 FROM import_lineage
                WHERE (source_namespace = NEW.source_namespace
                       AND source_key = NEW.source_key)
                      OR request_id = NEW.request_id
            )
            BEGIN SELECT RAISE(ABORT, 'Import lineage already exists'); END
        """)
    if dialect == "postgresql":
        op.execute("""
            CREATE FUNCTION reject_import_lineage_mutation() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Import lineage is immutable';
            END;
            $$
        """)
        op.execute("""
            CREATE TRIGGER import_lineage_no_mutation
            BEFORE UPDATE OR DELETE OR TRUNCATE ON import_lineage
            FOR EACH STATEMENT EXECUTE FUNCTION reject_import_lineage_mutation()
        """)
        op.execute(
            "REVOKE ALL ON TABLE import_lineage "
            "FROM PUBLIC, zepplin_service, zepplin_operator"
        )
        op.execute(
            "GRANT SELECT, INSERT ON import_lineage TO zepplin_operator"
        )
        op.execute("GRANT SELECT (id, role) ON account TO zepplin_operator")
        op.execute(
            "GRANT SELECT (id, active) ON leave_types TO zepplin_operator"
        )


def downgrade() -> None:
    """Drop lineage and remove the grants introduced by this revision."""
    op.drop_table("import_lineage")
    if op.get_context().dialect.name == "postgresql":
        op.execute("DROP FUNCTION reject_import_lineage_mutation()")
        op.execute("REVOKE SELECT (id, role) ON account FROM zepplin_operator")
        op.execute(
            "REVOKE SELECT (id, active) ON leave_types FROM zepplin_operator"
        )
