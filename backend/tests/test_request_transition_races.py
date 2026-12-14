"""Verify HTTP transition races on an isolated PostgreSQL database."""

from asyncio import Barrier, Runner, gather, wait_for
from contextlib import AsyncExitStack, asynccontextmanager
from json import dumps
from os import getenv
from pathlib import Path
from secrets import token_urlsafe
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import Connection, Update, insert, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.db.connection import DatabaseSettings, create_database_engine
from backend.db.models import audit_event, leave_requests, leave_types
from backend.tests.account_support import (
    ACCOUNTS,
    EMPLOYEE,
    expect,
    redeem,
    setup_token,
    sign_in,
)

ADMIN_REQUESTS = "/api/v1/admin/requests"
EMPLOYEE_REQUESTS = "/api/v1/requests"
POSTGRES_URL = getenv("ZEPPLIN_TEST_REVIEW_POSTGRES_URL")
RACE_CASES = {
    "withdraw-vs-approve": ("2028-05-10", "Withdrawn", "leave.withdraw"),
    "decline-vs-approve": ("2028-05-11", "Declined", "leave.decline"),
    "approve-vs-approve": ("2028-05-12", "Approved", "leave.approve"),
}


def _migrate(connection: Connection) -> None:
    if inspect(connection).get_table_names(schema="public"):
        pytest.fail("Use a fresh, empty review race database.")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


@asynccontextmanager
async def _postgres_context(account_client_context, tmp_path):
    if not POSTGRES_URL:
        pytest.fail("Set ZEPPLIN_TEST_REVIEW_POSTGRES_URL for race evidence.")
    settings = DatabaseSettings(database_url=SecretStr(POSTGRES_URL))
    parsed = settings.connection_url()
    if (
        parsed.get_backend_name() != "postgresql"
        or not (parsed.database or "").startswith("zepplin_test_")
    ):
        pytest.fail("Use a disposable zepplin_test_* PostgreSQL database.")

    class RacingSession(AsyncSession):
        """Synchronize separate transactions at the guarded write."""

        barrier = Barrier(2)

        async def execute(self, statement, *args, **kwargs):
            """Let both transactions reach the real conditional update."""
            if (
                isinstance(statement, Update)
                and statement.table.name == leave_requests.name
            ):
                connection = await self.connection()
                await connection.exec_driver_sql(
                    "SET LOCAL ROLE zepplin_service",
                )
                await self.barrier.wait()
            return await super().execute(statement, *args, **kwargs)

    engine = create_database_engine(settings)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(_migrate)
        owner_factory = async_sessionmaker(engine)
        async with account_client_context(
            tmp_path, settings, RacingSession,
        ) as clients:
            employee_id, type_id = await _seed(clients, owner_factory)
            yield clients, owner_factory, employee_id, type_id
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def postgres_race_context(account_client_context, tmp_path_factory):
    """Migrate once and keep both clients on one loop for all race cases."""
    with Runner() as runner:
        stack = AsyncExitStack()
        try:
            context = runner.run(stack.enter_async_context(_postgres_context(
                account_client_context, tmp_path_factory.mktemp("review-race"),
            )))
            yield runner, context
        finally:
            runner.run(stack.aclose())


async def _seed(clients, owner_factory) -> tuple[str, UUID]:
    admin, employee, _factory, _admin_id = clients
    created = await admin.post(ACCOUNTS, json=EMPLOYEE)
    expect(created, 201)
    employee_id = created.json()["account"]["id"]
    password = token_urlsafe(24)
    expect(await redeem(employee, setup_token(created), password), 204)
    signed_in = await sign_in(
        employee, EMPLOYEE["employee_identifier"], password,
    )
    expect(signed_in, 200)
    employee.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]
    type_id = uuid4()
    async with owner_factory.begin() as session:
        await session.execute(insert(leave_types).values(
            id=type_id, label="Synthetic annual leave",
        ))
    return employee_id, type_id

@pytest.mark.parametrize("case_name", list(RACE_CASES))
def test_postgres_http_transition_races(
    postgres_race_context, case_name: str,
) -> None:
    """FEAT-002, TASK-003, AC-005: reconcile losing HTTP transitions.

    Verify one winner, a terminal row, and one committed transition audit.
    """
    runner, context = postgres_race_context
    evidence = runner.run(_run_race(*context, case_name))
    print(f"REVIEW_RACE_EVIDENCE {dumps(evidence, sort_keys=True)}")


test_postgres_http_transition_races.__test__ = bool(POSTGRES_URL)


async def _run_race(clients, owner_factory, employee_id, type_id, case_name):
    admin, employee, _factory, admin_id = clients
    day, competing_status, action = RACE_CASES[case_name]
    actor = employee_id if competing_status == "Withdrawn" else str(admin_id)
    submission = await employee.post(EMPLOYEE_REQUESTS, json={
        "leave_type_id": str(type_id),
        "start_date": day,
        "end_date": day,
    })
    expect(submission, 201)
    reference = submission.json()["id"]
    detail = f"{ADMIN_REQUESTS}/{reference}"
    decision = f"{detail}/decision"
    if competing_status == "Withdrawn":
        competing = employee.post(
            f"{EMPLOYEE_REQUESTS}/{reference}/withdraw",
        )
    else:
        competing = admin.post(decision, json={"status": competing_status})
    outcomes = await wait_for(gather(
        admin.post(decision, json={"status": "Approved"}), competing,
    ), timeout=15)
    if sorted(result.status_code for result in outcomes) != [200, 409]:
        pytest.fail("Expected one committed transition and one conflict.")

    candidates = [
        ("Approved", "leave.approve", str(admin_id)),
        (competing_status, action, actor),
    ]
    winner_index = 0 if outcomes[0].status_code == 200 else 1
    winning_status, winning_action, winning_actor = candidates[winner_index]
    winner = outcomes[winner_index]
    loser = outcomes[1 - winner_index]
    expect(winner, 200)
    expect(loser, 409)
    if winner.json()["status"] != winning_status:
        pytest.fail("The winner returned the wrong terminal status.")
    if loser.json()["code"] != "conflict":
        pytest.fail("The losing transition returned the wrong error.")

    review = await admin.get(detail)
    expect(review, 200)
    queue = await admin.get(ADMIN_REQUESTS)
    expect(queue, 200)
    if (
        review.json()["status"] != winning_status
        or any(row["id"] == reference for row in queue.json())
    ):
        pytest.fail("Reconciliation did not expose the committed result.")

    request_id = reference.removeprefix("LR-")
    async with owner_factory() as session:
        rows = await session.scalars(select(leave_requests.c.status).where(
            leave_requests.c.id == UUID(request_id),
        ))
        if rows.all() != [winning_status]:
            pytest.fail("Expected exactly one terminal row, not Pending.")
        columns = audit_event.c
        audits = await session.execute(select(
            columns.action, columns.actor_id, columns.outcome,
        ).where(columns.target_id == request_id))
        entries = audits.all()
        expected = {
            ("leave.submit", employee_id, "succeeded"),
            (winning_action, winning_actor, "succeeded"),
        }
        if len(entries) != 2 or set(entries) != expected:
            pytest.fail("Expected one submission and one transition audit.")

    return {
        "case": case_name,
        "winning_status": winning_status,
        "losing_http_status": loser.status_code,
        "committed_transition_audit_count": sum(
            entry.action != "leave.submit" for entry in entries
        ),
    }
