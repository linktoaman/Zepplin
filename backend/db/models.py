"""Define shared database metadata and table layouts."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    Uuid,
    func,
    text,
)

metadata = MetaData(naming_convention={
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
})

audit_event = Table(
    "audit_event",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("actor_id", String(128), nullable=False),
    Column("action", String(64), nullable=False),
    Column("target_id", String(128), nullable=False),
    Column(
        "occurred_at", DateTime(timezone=True), nullable=False,
        server_default=func.now(),
    ),
    Column("outcome", String(16), nullable=False),
    CheckConstraint("outcome IN ('succeeded', 'failed')", name="outcome"),
)

account = Table(
    "account",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("employee_identifier", String(128), nullable=False, unique=True),
    Column("display_name", String(128), nullable=False),
    Column("role", String(16), nullable=False, server_default="employee"),
    Column("active", Boolean, nullable=False, server_default=text("TRUE")),
    Column("password_hash", String(256)),
    CheckConstraint("role IN ('admin', 'employee')", name="role"),
)
_admin_only = account.c.role == "admin"
Index(
    "uq_account_designated_admin", account.c.role, unique=True,
    postgresql_where=_admin_only, sqlite_where=_admin_only,
)

password_setup_token = Table(
    "password_setup_token",
    metadata,
    Column("digest", String(64), primary_key=True),
    Column(
        "account_id", Uuid, ForeignKey("account.id"),
        nullable=False, unique=True,
    ),
    Column("expires_at", BigInteger, nullable=False),
)

auth_session = Table(
    "auth_session",
    metadata,
    Column("digest", String(64), primary_key=True),
    Column("account_id", Uuid, ForeignKey("account.id"), nullable=False),
    Column("csrf_token", String(64), nullable=False),
    Column("expires_at", BigInteger, nullable=False),
    Index("ix_auth_session_account_id", "account_id"),
)

auth_rate_limit = Table(
    "auth_rate_limit",
    metadata,
    Column("bucket", String(64), primary_key=True),
    Column("attempts", Integer, nullable=False),
    Column("expires_at", BigInteger, nullable=False),
)

leave_types = Table(
    "leave_types",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("label", String(128), nullable=False),
    Column("active", Boolean, nullable=False, server_default=text("TRUE")),
    CheckConstraint("length(trim(label)) BETWEEN 1 AND 128", name="label"),
)

leave_requests = Table(
    "leave_requests",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("employee_id", Uuid, ForeignKey("account.id"), nullable=False),
    Column(
        "leave_type_id", Uuid, ForeignKey("leave_types.id"), nullable=False,
    ),
    Column("start_date", Date, nullable=False),
    Column("end_date", Date, nullable=False),
    Column("note", Text),
    Column("status", String(16), nullable=False, server_default="Pending"),
    Column(
        "created_at", DateTime(timezone=True), nullable=False,
        server_default=func.now(),
    ),
    Column(
        "updated_at", DateTime(timezone=True), nullable=False,
        server_default=func.now(),
    ),
    Column("source", String(16), nullable=False, server_default="native"),
    CheckConstraint(
        "start_date >= '0001-01-01' AND end_date <= '9999-12-31' "
        "AND start_date <= end_date",
        name="dates",
    ),
    CheckConstraint(
        "date(start_date, '+0 days') IS start_date "
        "AND date(end_date, '+0 days') IS end_date",
        name="sqlite_calendar_dates",
    ).ddl_if(dialect="sqlite"),
    CheckConstraint(
        "status IN ('Pending', 'Approved', 'Declined', 'Withdrawn')",
        name="status",
    ),
    CheckConstraint("source IN ('native', 'legacy')", name="source"),
    Index("ix_leave_requests_leave_type_id", "leave_type_id"),
)
Index(
    "ix_leave_requests_employee_history", leave_requests.c.employee_id,
    leave_requests.c.created_at.desc(), leave_requests.c.id.desc(),
)
_pending_only = leave_requests.c.status == "Pending"
Index(
    "ix_leave_requests_pending", leave_requests.c.created_at,
    leave_requests.c.id, postgresql_where=_pending_only,
    sqlite_where=_pending_only,
)

import_lineage = Table(
    "import_lineage",
    metadata,
    Column("source_namespace", String(255), primary_key=True),
    Column("source_key", String(255), primary_key=True),
    Column(
        "request_id", Uuid, ForeignKey("leave_requests.id"),
        nullable=False, unique=True,
    ),
    Column("source_digest", String(64), nullable=False),
    CheckConstraint(
        "length(trim(source_namespace)) BETWEEN 1 AND 255",
        name="source_namespace",
    ),
    CheckConstraint(
        "length(trim(source_key)) BETWEEN 1 AND 255", name="source_key",
    ),
    CheckConstraint("length(source_digest) = 64", name="source_digest"),
)
