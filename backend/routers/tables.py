from __future__ import annotations

from fastapi import APIRouter, Depends

from ..auth import require_session
from ..errors import http_for_table
from ..models import DatabaseTables, TablePreview
from ..services import tables
from .common import check_database, require_database_exists

router = APIRouter(prefix="/api/databases", tags=["tables"])


@router.get("/{name}/tables", operation_id="listDatabaseTables")
def list_database_tables(
    name: str,
    _: str = Depends(require_session),
) -> DatabaseTables:
    database = check_database(name)
    require_database_exists(database)
    try:
        return tables.list_tables(database)
    except tables.TableError as cause:
        raise http_for_table(cause) from cause


@router.get("/{name}/table", operation_id="previewDatabaseTable")
def preview_database_table(
    name: str,
    schema: str,
    table: str,
    _: str = Depends(require_session),
) -> TablePreview:
    database = check_database(name)
    require_database_exists(database)
    try:
        return tables.preview_table(database, schema, table)
    except tables.TableError as cause:
        raise http_for_table(cause) from cause
