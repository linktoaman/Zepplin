"""Define shared database metadata and the audit record layout."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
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
