"""Append structured audit events without accepting arbitrary payloads."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import audit_event


class AuditEvent(BaseModel):
    """Hold trusted actor, action, target or run ID, and outcome only."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    actor_id: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    action: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    target_id: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    outcome: Literal["succeeded", "failed"]


async def append_audit_event(session: AsyncSession, event: AuditEvent) -> UUID:
    """Append within the caller's transaction and return the generated ID."""
    event_id = uuid4()
    await session.execute(
        insert(audit_event).values(id=event_id, **event.model_dump()),
    )
    return event_id
