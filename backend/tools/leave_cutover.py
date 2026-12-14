"""Run the restricted PostgreSQL leave cutover utility."""

import argparse
import asyncio
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from stat import S_IMODE
from typing import TextIO, cast
from uuid import UUID, uuid4

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.db.connection import DatabaseSettings, create_database_engine
from backend.services.cutover import (
    CutoverOptions,
    CutoverReport,
    audit_failed_import,
    run_cutover,
)
from backend.services.leave import LeaveStatus

_CANONICAL_STATUSES: dict[str, LeaveStatus] = {
    "Pending": "Pending", "Approved": "Approved",
    "Declined": "Declined", "Withdrawn": "Withdrawn",
}


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.exit(2, "Invalid cutover arguments; see --help.\n")


class _InputError(ValueError):
    def __init__(self, field: str, code: str) -> None:
        super().__init__(code)
        self.field = field
        self.code = code


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("preview", "import", "reconcile"))
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--source-namespace", required=True)
    parser.add_argument("--cutover-date", required=True)
    parser.add_argument("--employee-map", type=Path, required=True)
    parser.add_argument("--leave-type-map", type=Path, required=True)
    parser.add_argument("--status-map", type=Path)
    parser.add_argument("--preserve-notes", action="store_true")
    parser.add_argument("--post-launch", action="store_true")
    args = parser.parse_args(argv)
    if args.post_launch and args.mode != "reconcile":
        parser.error("--post-launch is only available for reconciliation")
    return args


def _unique_object(pairs: list[tuple[str, str]]) -> dict[str, str]:
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate mapping key.")
    return values


def _read_map(path: Path) -> dict[str, str]:
    data = json.loads(
        path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object,
    )
    if not isinstance(data, dict) or any(
        not key or key != key.strip() or not key.isprintable()
        or not isinstance(value, str)
        for key, value in data.items()
    ):
        raise ValueError("Expected a JSON object of string mappings.")
    return data


def _options(args: argparse.Namespace) -> CutoverOptions:
    statuses = _CANONICAL_STATUSES
    if args.status_map:
        try:
            raw = _read_map(args.status_map)
            if not raw or set(raw.values()) - _CANONICAL_STATUSES.keys():
                raise ValueError("Invalid status map.")
            statuses = cast(dict[str, LeaveStatus], raw)
        except (OSError, ValueError, RecursionError) as error:
            raise _InputError("status_map", "invalid_mapping_file") from error
    return CutoverOptions(
        source_namespace=args.source_namespace,
        cutover_date=args.cutover_date,
        statuses=statuses,
        employees=_uuid_map(args.employee_map, "employee_map"),
        leave_types=_uuid_map(args.leave_type_map, "leave_type_map"),
        preserve_notes=args.preserve_notes,
    )


def _uuid_map(path: Path, field: str) -> dict[str, tuple[UUID]]:
    try:
        return {
            key: (UUID(target),)
            for key, target in _read_map(path).items()
        }
    except (OSError, ValueError, RecursionError) as error:
        raise _InputError(field, "invalid_mapping_file") from error


@contextmanager
def _private_report(run_id: UUID) -> Iterator[TextIO]:
    directory = Path(os.environ.get("CUTOVER_REPORT_DIR", ""))
    if not directory.is_absolute():
        raise ValueError("An absolute private report directory is required.")
    directory_fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory_fd)
        if info.st_uid != os.geteuid() or S_IMODE(info.st_mode) != 0o700:
            raise ValueError("Report directory must be operator-private.")
        report_fd = os.open(
            f"{run_id}.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600, dir_fd=directory_fd,
        )
        with os.fdopen(report_fd, "w", encoding="utf-8") as stream:
            yield stream
    finally:
        os.close(directory_fd)


async def _execute(args: argparse.Namespace, run_id: UUID) -> CutoverReport:
    url = os.environ.get("CUTOVER_DATABASE_URL", "")
    actor_id = os.environ.get("CUTOVER_OPERATOR_ID", "").strip()
    if not url or not 1 <= len(actor_id) <= 128 or not actor_id.isprintable():
        raise ValueError("Operator database URL and audit identity required.")
    settings = DatabaseSettings(database_url=url)
    if settings.connection_url().get_backend_name() != "postgresql":
        raise ValueError("The operator utility requires PostgreSQL.")

    engine = create_database_engine(settings)
    factory = async_sessionmaker(engine)
    try:
        options = _options(args)
        with args.csv.open(encoding="utf-8", newline="") as lines:
            return await run_cutover(
                factory, args.mode, lines, options, run_id=run_id,
                actor_id=actor_id, pre_launch=not args.post_launch,
            )
    except (OSError, _InputError) as error:
        report = CutoverReport(str(run_id), outcome="input_failed", invalid=1)
        field, reason = "csv", "unreadable_csv"
        if isinstance(error, _InputError):
            field, reason = error.field, error.code
        report.rows.append({
            "outcome": "invalid", "field": field, "reason": reason,
        })
        if args.mode == "import":
            await audit_failed_import(factory, report, actor_id)
        return report
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    """Write the structured report privately and return a process status."""
    args = _parse_args(argv)
    run_id = uuid4()
    try:
        with _private_report(run_id) as stream:
            try:
                report = asyncio.run(_execute(args, run_id))
            except (ValueError, SQLAlchemyError):
                report = CutoverReport(str(run_id), outcome="setup_failed")
            json.dump(asdict(report), stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
    except (OSError, ValueError):
        print(json.dumps({"run_id": str(run_id), "outcome": "report_failed"}))
        return 2

    print(json.dumps({"run_id": report.run_id, "outcome": report.outcome}))
    return 0 if report.outcome == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
