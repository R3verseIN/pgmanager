from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from .. import config
from ..auth import require_session
from ..errors import http_for_backup, http_for_job
from ..models import (
    BackupConfig,
    BackupDatabase,
    BackupDatabaseSummary,
    BackupJob,
    BackupScheduleRequest,
    OkResponse,
    RestoreAsNewRequest,
    RestoreRequest,
    SavedBackupSchedule,
)
from ..services import jobs
from ..services.backup import errors as backup_errors
from ..services.backup import operations, restore, schedules, storage
from .common import check_database, require_database_exists

router = APIRouter(prefix="/api/backups", tags=["backups"])


def require_backup_enabled() -> None:
    try:
        schedules.require_enabled()
    except backup_errors.BackupError as cause:
        raise http_for_backup(cause) from cause


@router.get("/config", operation_id="getBackupConfig")
def backup_config(
    _: str = Depends(require_session),
) -> BackupConfig:
    encryption_available = config.BACKUP_ENCRYPTION_KEY is not None
    if not config.BACKUP_ENABLED:
        return BackupConfig(
            enabled=False,
            encryption_available=encryption_available,
            schedules={},
        )
    try:
        return BackupConfig(
            enabled=True,
            encryption_available=encryption_available,
            schedules=schedules.get_schedules(),
        )
    except backup_errors.BackupError as cause:
        raise http_for_backup(cause) from cause


@router.put(
    "/schedules/{database}",
    operation_id="saveBackupSchedule",
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def save_backup_schedule(
    database: str, req: BackupScheduleRequest
) -> SavedBackupSchedule:
    database = check_database(database)
    require_database_exists(database)
    try:
        entry = schedules.save_schedule(
            database, req.interval_minutes, req.keep, req.encrypt
        )
    except backup_errors.BackupError as cause:
        raise http_for_backup(cause) from cause
    return SavedBackupSchedule(database=database, **entry)


@router.delete(
    "/schedules/{database}",
    operation_id="deleteBackupSchedule",
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def delete_backup_schedule(database: str) -> OkResponse:
    database = check_database(database)
    try:
        deleted = schedules.delete_schedule(database)
    except backup_errors.BackupError as cause:
        raise http_for_backup(cause) from cause
    if not deleted:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"No backup schedule configured for database '{database}'",
        )
    return OkResponse(ok=True)


@router.post(
    "/schedules/{database}/run",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="runBackupNow",
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def run_backup_now(database: str) -> BackupJob:
    database = check_database(database)
    require_database_exists(database)
    try:
        if database not in schedules.get_schedules():
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"No backup schedule configured for database '{database}'",
            )
        return BackupJob.model_validate(operations.start_backup(database))
    except backup_errors.BackupError as cause:
        raise http_for_backup(cause) from cause
    except jobs.JobError as cause:
        raise http_for_job(cause) from cause


@router.get(
    "",
    operation_id="listBackupDatabases",
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def list_backup_databases() -> list[BackupDatabaseSummary]:
    try:
        return [
            BackupDatabaseSummary.model_validate(item)
            for item in storage.list_backup_databases()
        ]
    except backup_errors.BackupError as cause:
        raise http_for_backup(cause) from cause


@router.post(
    "/restore",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="restoreBackup",
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def restore_backup(req: RestoreRequest) -> BackupJob:
    database = check_database(req.database)
    try:
        return BackupJob.model_validate(restore.start_restore(database, req.key))
    except backup_errors.BackupError as cause:
        raise http_for_backup(cause) from cause
    except jobs.JobError as cause:
        raise http_for_job(cause) from cause


@router.post(
    "/restore-new",
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="restoreBackupAsNew",
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def restore_backup_as_new(req: RestoreAsNewRequest) -> BackupJob:
    source_database = check_database(req.source_database)
    target_database = check_database(req.target_database)
    try:
        return BackupJob.model_validate(
            restore.start_restore_as_new(
                source_database, req.key, target_database
            )
        )
    except backup_errors.BackupError as cause:
        raise http_for_backup(cause) from cause
    except jobs.JobError as cause:
        raise http_for_job(cause) from cause


@router.get(
    "/jobs",
    operation_id="listBackupJobs",
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def list_backup_jobs(
    database: str | None = None, active: bool = False
) -> list[BackupJob]:
    if database is not None:
        database = check_database(database)
    return [
        BackupJob.model_validate(job)
        for job in jobs.manager.list_jobs(database=database, active_only=active)
    ]


@router.get(
    "/jobs/{job_id}",
    operation_id="getBackupJob",
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def get_backup_job(job_id: str) -> BackupJob:
    try:
        return BackupJob.model_validate(jobs.manager.get(job_id))
    except jobs.JobError as cause:
        raise http_for_job(cause) from cause


@router.get(
    "/{database}",
    operation_id="listDatabaseBackups",
    dependencies=[Depends(require_session), Depends(require_backup_enabled)],
)
def list_database_backups(database: str) -> BackupDatabase:
    database = check_database(database)
    try:
        return BackupDatabase.model_validate(
            storage.list_database_backups(database)
        )
    except backup_errors.BackupError as cause:
        raise http_for_backup(cause) from cause
