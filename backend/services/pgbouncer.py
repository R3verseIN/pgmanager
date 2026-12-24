"""Keep PgBouncer's HBA rules and tuning in sync with the app."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import psycopg2
from pydantic import ValidationError

from .. import config, db
from ..models import PgBouncerTuning

BASE_RULES = """# Managed by pgmanager - do not edit
host all pgbouncer_auth 172.16.0.0/12 trust
host all pgbouncer_auth 192.168.0.0/16 trust
host all pgbouncer_auth 10.0.0.0/8 trust
host all pgmanager 172.16.0.0/12 scram-sha-256
host all pgmanager 192.168.0.0/16 scram-sha-256
host all pgmanager 10.0.0.0/8 scram-sha-256"""

TUNING_FIELDS = tuple(PgBouncerTuning.model_fields)
_tuning_lock = threading.Lock()


class PgBouncerError(RuntimeError):
    pass


def _connect_admin():
    deadline = time.monotonic() + 30
    while True:
        try:
            return psycopg2.connect(
                host="pgbouncer",
                port=6432,
                dbname="pgbouncer",
                user="pgbouncer_auth",
                connect_timeout=3,
                sslmode="require",
            )
        except psycopg2.Error as cause:
            if time.monotonic() >= deadline:
                raise PgBouncerError(
                    f"Cannot connect to PgBouncer admin console: {cause}"
                ) from cause
            time.sleep(1)


def _admin_rows(command: str) -> list[tuple]:
    connection = _connect_admin()
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            try:
                cursor.execute(command)
            except psycopg2.Error as cause:
                raise PgBouncerError(
                    f"PgBouncer command {command!r} failed: {cause}"
                ) from cause
            if cursor.description is None:
                return []
            return list(cursor.fetchall())
    finally:
        connection.close()


def reload() -> None:
    _admin_rows("RELOAD")


def _database_command(command: str, database: str) -> None:
    if not config.NAME_RE.match(database):
        raise PgBouncerError(f"Invalid database name for PgBouncer: {database!r}")
    _admin_rows(f"{command} {database}")


def disable_database(database: str) -> None:
    _database_command("DISABLE", database)


def kill_database(database: str) -> None:
    _database_command("KILL", database)


def resume_database(database: str) -> None:
    _database_command("RESUME", database)


def enable_database(database: str) -> None:
    _database_command("ENABLE", database)


def render_hba(users: list[tuple[str, str]]) -> str:
    """Build the complete HBA file for a list of (username, database) pairs."""
    lines = [BASE_RULES]
    for username, database_name in users:
        lines.append(f"host {database_name} {username} 0.0.0.0/0 scram-sha-256")
        lines.append(f"host {database_name} {username} ::0/0 scram-sha-256")
    lines.append("host all all 0.0.0.0/0 reject")
    lines.append("host all all ::0/0 reject")
    return "\n".join(lines) + "\n"


def render_tuning_ini(tuning: PgBouncerTuning) -> str:
    values = tuning.model_dump()
    lines = ["# Managed by pgmanager - do not edit"]
    for field in TUNING_FIELDS:
        lines.append(f"{field} = {values[field]}")
    return "\n".join(lines) + "\n"


def load_tuning() -> PgBouncerTuning:
    path = config.PGBOUNCER_TUNING_PATH
    if not path.is_file():
        return PgBouncerTuning()
    try:
        raw = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as cause:
        raise PgBouncerError(
            f"Cannot read PgBouncer tuning config at {path}: {cause}"
        ) from cause
    if not isinstance(raw, dict) or set(raw) != set(TUNING_FIELDS):
        raise PgBouncerError(
            f"Invalid PgBouncer tuning config at {path}: expected keys "
            + ", ".join(TUNING_FIELDS)
        )
    try:
        return PgBouncerTuning.model_validate(raw)
    except ValidationError as cause:
        raise PgBouncerError(
            f"Invalid PgBouncer tuning config at {path}: {cause}"
        ) from cause


def _atomic_write(path: Path, content: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(content)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except OSError as cause:
        raise PgBouncerError(f"Cannot write {path}: {cause}") from cause


def _snapshot(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        return path.read_text()
    except OSError as cause:
        raise PgBouncerError(f"Cannot read {path}: {cause}") from cause


def _restore(path: Path, content: str | None) -> None:
    if content is None:
        try:
            path.unlink(missing_ok=True)
        except OSError as cause:
            raise PgBouncerError(f"Cannot remove {path}: {cause}") from cause
        return
    _atomic_write(path, content)


def apply_saved_tuning() -> None:
    tuning = load_tuning()
    _atomic_write(config.PGBOUNCER_TUNING_INCLUDE, render_tuning_ini(tuning))


def _read_runtime_tuning() -> dict[str, int]:
    rows = _admin_rows("SHOW CONFIG")
    runtime = {str(row[0]): str(row[1]) for row in rows if len(row) >= 2}
    result: dict[str, int] = {}
    for field in TUNING_FIELDS:
        if field not in runtime:
            raise PgBouncerError(f"PgBouncer did not report setting '{field}'")
        try:
            result[field] = int(runtime[field])
        except ValueError as cause:
            raise PgBouncerError(
                f"PgBouncer reported non-integer value for '{field}': "
                f"{runtime[field]!r}"
            ) from cause
    return result


def _verify_applied(tuning: PgBouncerTuning) -> None:
    expected = tuning.model_dump()
    actual = _read_runtime_tuning()
    mismatches = [
        f"{field}: expected {expected[field]}, got {actual[field]}"
        for field in TUNING_FIELDS
        if actual[field] != expected[field]
    ]
    if mismatches:
        raise PgBouncerError(
            "PgBouncer did not apply tuning: " + "; ".join(mismatches)
        )


def save_tuning(tuning: PgBouncerTuning) -> PgBouncerTuning:
    with _tuning_lock:
        config_path = config.PGBOUNCER_TUNING_PATH
        include_path = config.PGBOUNCER_TUNING_INCLUDE
        previous_config = _snapshot(config_path)
        previous_include = _snapshot(include_path)
        try:
            _atomic_write(
                config_path,
                json.dumps(tuning.model_dump(), indent=2, sort_keys=True) + "\n",
            )
            _atomic_write(include_path, render_tuning_ini(tuning))
            reload()
            _verify_applied(tuning)
        except Exception as cause:
            rollback_errors: list[str] = []
            for path, previous in (
                (config_path, previous_config),
                (include_path, previous_include),
            ):
                try:
                    _restore(path, previous)
                except Exception as rollback_cause:
                    rollback_errors.append(str(rollback_cause))
            try:
                reload()
            except Exception as rollback_cause:
                rollback_errors.append(f"reload old config failed: {rollback_cause}")
            if rollback_errors:
                raise PgBouncerError(
                    f"Failed to apply PgBouncer tuning: {cause}; "
                    f"rollback failed: {'; '.join(rollback_errors)}"
                ) from cause
            raise PgBouncerError(
                f"Failed to apply PgBouncer tuning: {cause}"
            ) from cause
        return tuning


def sync() -> None:
    users = db.run(
        "SELECT username, database_name FROM managed_users ORDER BY username"
    )
    config.HBA_PATH.write_text(render_hba(users))
    reload()
