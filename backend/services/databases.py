from __future__ import annotations

from .. import config, db

_DATABASE_STATS_QUERY = """
SELECT d.datname,
       pg_database_size(d.oid),
       (
           SELECT count(*)
           FROM pg_stat_activity a
           WHERE a.datname = d.datname
             AND a.backend_type = 'client backend'
       )
FROM pg_database d
WHERE d.datistemplate = false
"""


def _row_to_database(row: tuple[object, ...]) -> dict[str, object]:
    name, size_bytes, connections = row
    return {
        "name": str(name),
        "size_bytes": int(size_bytes),  # type: ignore[arg-type]
        "connections": int(connections),  # type: ignore[arg-type]
    }


def list_databases() -> list[dict[str, object]]:
    rows = db.run(_DATABASE_STATS_QUERY + " ORDER BY d.datname")
    return [
        _row_to_database(row)
        for row in rows
        if str(row[0]) not in config.PROTECTED_DATABASES
    ]


def get_database(name: str) -> dict[str, object] | None:
    rows = db.run(
        _DATABASE_STATS_QUERY + " AND d.datname = %s",
        (name,),
    )
    if not rows:
        return None
    return _row_to_database(rows[0])
