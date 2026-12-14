"""Exercise the leave service on SQLite and optionally PostgreSQL."""

from asyncio import Barrier, gather, run, wait_for
from contextlib import asynccontextmanager
from datetime import date
from os import getenv
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr, ValidationError
from sqlalchemy import Connection, event, func, insert, inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.api.main import create_app
from backend.db.connection import DatabaseSettings, create_database_engine
from backend.db.models import account, audit_event, leave_requests, leave_types
from backend.services import leave
from backend.services.accounts import Account, SessionFactory

ACTIVE_TYPE = uuid4()
INACTIVE_TYPE = uuid4()
VALID_PAYLOAD = {
    "leave_type_id": str(ACTIVE_TYPE),
    "start_date": "2028-02-29",
    "end_date": "2028-02-29",
}


async def _seed(factory: SessionFactory) -> tuple[Account, Account, Account]:
    owner = Account(
        id=uuid4(), employee_identifier="owner", display_name="Owner",
        role="employee", active=True,
    )
    outsider = Account(
        id=uuid4(), employee_identifier="other", display_name="Other",
        role="employee", active=True,
    )
    reviewer = Account(
        id=uuid4(), employee_identifier="reviewer",
        display_name="Reviewer", role="admin", active=True,
    )
    async with factory.begin() as session:
        await session.execute(insert(account), [
            actor.model_dump() for actor in (owner, outsider, reviewer)
        ])
        await session.execute(insert(leave_types), [
            {"id": ACTIVE_TYPE, "label": "Selectable", "active": True},
            {"id": INACTIVE_TYPE, "label": "Retired", "active": False},
        ])
    return owner, outsider, reviewer


@asynccontextmanager
async def _database(tmp_path: Path):
    app = create_app(tmp_path, database_settings=DatabaseSettings(
        database_url=SecretStr(f"sqlite+aiosqlite:///{tmp_path / 'leave.db'}"),
    ))
    async with app.router.lifespan_context(app):
        factory = app.state.session_factory
        yield (factory, *(await _seed(factory)))


def _migrate_empty_postgres(connection: Connection) -> None:
    if inspect(connection).get_table_names(schema="public"):
        pytest.fail("The PostgreSQL evidence database must be empty.")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


@asynccontextmanager
async def _race_database(tmp_path: Path, postgres: bool):
    if not postgres:
        async with _database(tmp_path) as (factory, *actors):
            yield factory, factory, factory, actors
        return

    url = getenv("ZEPPLIN_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Set ZEPPLIN_TEST_POSTGRES_URL for PostgreSQL evidence.")
    settings = DatabaseSettings(database_url=SecretStr(url))
    parsed = settings.connection_url()
    if (
        parsed.get_backend_name() != "postgresql"
        or not (parsed.database or "").startswith("zepplin_test_")
    ):
        pytest.fail("Use a disposable zepplin_test_* PostgreSQL database.")

    owner_engine = create_database_engine(settings)
    service_engine = create_database_engine(settings)

    @event.listens_for(service_engine.sync_engine, "begin")
    def use_service_role(connection: Connection) -> None:
        connection.exec_driver_sql("SET LOCAL ROLE zepplin_service")

    barrier = Barrier(2)

    class RacingSession(AsyncSession):
        """Hold two service transactions open before either update."""

        _reached_barrier = False

        async def execute(self, statement, *args, **kwargs):
            if not self._reached_barrier:
                await self.connection()
                await barrier.wait()
                self._reached_barrier = True
            return await super().execute(statement, *args, **kwargs)

    try:
        async with owner_engine.begin() as connection:
            await connection.run_sync(_migrate_empty_postgres)
        owner_factory = async_sessionmaker(owner_engine)
        service_factory = async_sessionmaker(service_engine)
        racing_factory = async_sessionmaker(
            service_engine, class_=RacingSession,
        )
        actors = await _seed(owner_factory)
        yield service_factory, racing_factory, owner_factory, actors
    finally:
        await service_engine.dispose()
        await owner_engine.dispose()


def test_submit_valid_dates_and_reject_invalid_fields(tmp_path: Path) -> None:
    """Run f59e971cbde147ffb3998230d92b757a / TASK-001 / AC-001.

    Verify valid dates save and invalid fields create no request or audit.
    """
    async def scenario() -> None:
        async with _database(tmp_path) as (factory, owner, _, _reviewer):
            valid = leave.LeaveSubmission.model_validate(VALID_PAYLOAD)
            first = await leave.submit_leave(factory, owner, valid)
            duplicate = await leave.submit_leave(factory, owner, valid)
            ranged = await leave.submit_leave(
                factory, owner, leave.LeaveSubmission.model_validate({
                    **VALID_PAYLOAD, "end_date": "2028-03-01",
                    "note": "  Full calendar days.  ",
                }),
            )
            blank = await leave.submit_leave(
                factory, owner, leave.LeaveSubmission.model_validate({
                    **VALID_PAYLOAD, "note": " \t\n ",
                }),
            )
            if (first.status, first.source) != ("Pending", "native"):
                pytest.fail("Submission must start as native Pending leave.")
            if first.employee_id != owner.id:
                pytest.fail("Submission did not use the authenticated owner.")
            leap_day = date(2028, 2, 29)
            if (first.start_date, first.end_date) != (leap_day, leap_day):
                pytest.fail("Submission did not preserve equal leap dates.")
            if first.id == duplicate.id:
                pytest.fail("Matching dates did not create a new request.")
            if first.note is not None or blank.note is not None:
                pytest.fail("Omitted and blank notes must be stored as null.")
            if ranged.end_date != date(2028, 3, 1):
                pytest.fail("Submission did not preserve the range end.")
            if ranged.note != "Full calendar days.":
                pytest.fail("Submission did not trim the note.")

            for invalid in (
                {"start_date": "2027-02-29"}, {"end_date": "2028-02-28"},
                {"end_date": "2028-02-29T00:00:00Z"}, {"start_date": None},
                {"leave_type_id": "invalid"}, {"note": 123},
                {"status": "Approved"}, {"employee_id": str(owner.id)},
            ):
                with pytest.raises(ValidationError):
                    leave.LeaveSubmission.model_validate({
                        **VALID_PAYLOAD, **invalid,
                    })
            for field in ("leave_type_id", "start_date", "end_date"):
                with pytest.raises(ValidationError):
                    leave.LeaveSubmission.model_validate({
                        key: value for key, value in VALID_PAYLOAD.items()
                        if key != field
                    })

            for unavailable in (INACTIVE_TYPE, uuid4()):
                invalid_catalog = leave.LeaveSubmission.model_validate({
                    **VALID_PAYLOAD, "leave_type_id": str(unavailable),
                })
                with pytest.raises(leave.LeaveError) as rejected:
                    await leave.submit_leave(factory, owner, invalid_catalog)
                if rejected.value.status != 422 or rejected.value.fields != {
                    "leave_type_id": "Select an active leave type.",
                }:
                    pytest.fail("Expected an active leave type field error.")

            async with factory.begin() as session:
                await session.execute(update(leave_types).where(
                    leave_types.c.id == ACTIVE_TYPE,
                ).values(active=False))
                count = await session.scalar(
                    select(func.count()).select_from(leave_requests),
                )
                if count != 4:
                    pytest.fail(f"Expected four requests; found {count}.")
                events = await session.execute(select(
                    audit_event.c.action, audit_event.c.target_id,
                ))
                if set(events.all()) != {
                    ("leave.submit", str(request.id))
                    for request in (first, duplicate, ranged, blank)
                }:
                    pytest.fail("Submission audits did not match valid rows.")
            if await leave.list_active_leave_types(factory) != []:
                pytest.fail("Inactive types must not appear in the catalog.")

    run(scenario())


@pytest.mark.parametrize(
    "postgres",
    [False, True] if getenv("ZEPPLIN_TEST_POSTGRES_URL") else [False],
    ids=lambda postgres: "postgres" if postgres else "sqlite",
)
def test_terminal_transition_wins_once_and_keeps_scope(
    tmp_path: Path, postgres: bool,
) -> None:
    """Run f59e971cbde147ffb3998230d92b757a / TASK-001 / AC-002.

    Verify competing transitions cannot overwrite a winner or double-audit.
    """
    async def scenario() -> None:
        async with _race_database(tmp_path, postgres) as (
            factory, racing_factory, audit_factory, actors,
        ):
            owner, outsider, admin = actors
            initial = await leave.submit_leave(
                factory, owner,
                leave.LeaveSubmission.model_validate(VALID_PAYLOAD),
            )
            with pytest.raises(leave.LeaveError) as forbidden:
                await leave.transition_leave(
                    factory, owner, initial.id, "Approved",
                )
            if forbidden.value.status != 403:
                pytest.fail("Employee decisions must be forbidden.")

            outcomes = await wait_for(
                gather(
                    leave.transition_leave(
                        racing_factory, admin, initial.id, "Declined",
                    ),
                    leave.transition_leave(
                        racing_factory, owner, initial.id, "Withdrawn",
                    ),
                    return_exceptions=True,
                ),
                timeout=15,
            )
            winners = [
                item for item in outcomes
                if isinstance(item, leave.LeaveRequest)
            ]
            errors = [
                item for item in outcomes if isinstance(item, leave.LeaveError)
            ]
            if len(winners) != 1 or len(errors) != 1:
                kinds = [type(item).__name__ for item in outcomes]
                pytest.fail(f"Expected one winner and one conflict: {kinds}")
            if errors[0].status != 409:
                pytest.fail("The losing transition must return HTTP 409.")
            winner = winners[0]
            exclude = {"status", "updated_at"}
            if winner.model_dump(exclude=exclude) != initial.model_dump(
                exclude=exclude,
            ):
                pytest.fail("The transition changed original request details.")

            with pytest.raises(leave.LeaveError) as stale:
                await leave.transition_leave(
                    factory, admin, initial.id, "Approved",
                )
            if stale.value.status != 409:
                pytest.fail("A terminal request must return HTTP 409.")
            for unavailable in (initial.id, uuid4()):
                with pytest.raises(leave.LeaveError) as missing:
                    await leave.transition_leave(
                        factory, outsider, unavailable, "Withdrawn",
                    )
                if (missing.value.status, str(missing.value)) != (
                    404, "Request is unavailable.",
                ):
                    pytest.fail("The response disclosed request ownership.")

            async with audit_factory() as session:
                status = await session.scalar(select(
                    leave_requests.c.status,
                ).where(leave_requests.c.id == initial.id))
                if status != winner.status:
                    pytest.fail("The final status did not match the winner.")
                events = await session.execute(select(
                    audit_event.c.action, audit_event.c.actor_id,
                ).where(audit_event.c.target_id == str(initial.id)))
                decision = (
                    ("leave.decline", str(admin.id))
                    if winner.status == "Declined"
                    else ("leave.withdraw", str(owner.id))
                )
                rows = events.all()
                expected = {("leave.submit", str(owner.id)), decision}
                if len(rows) != 2 or set(rows) != expected:
                    pytest.fail("Expected one submission and one decision.")

    run(scenario())


def test_audit_failure_rolls_back_mutations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Run f59e971cbde147ffb3998230d92b757a / TASK-001 / AC-001.

    Also covers AC-002: failed audits roll back either mutation.
    """
    async def fail_audit(*_args):
        raise RuntimeError("Simulated audit failure.")

    async def scenario() -> None:
        async with _database(tmp_path) as (factory, owner, _outsider, admin):
            data = leave.LeaveSubmission.model_validate(VALID_PAYLOAD)
            initial = await leave.submit_leave(factory, owner, data)
            monkeypatch.setattr(leave, "append_audit_event", fail_audit)

            with pytest.raises(RuntimeError, match="Simulated audit failure"):
                await leave.submit_leave(factory, owner, data)
            with pytest.raises(RuntimeError, match="Simulated audit failure"):
                await leave.transition_leave(
                    factory, admin, initial.id, "Approved",
                )

            async with factory() as session:
                result = await session.execute(select(
                    leave_requests.c.id, leave_requests.c.status,
                ))
                if result.all() != [(initial.id, "Pending")]:
                    pytest.fail("Audit failure must roll back leave changes.")
                count = await session.scalar(
                    select(func.count()).select_from(audit_event),
                )
                if count != 1:
                    pytest.fail("Only the original audit should remain.")

    run(scenario())
