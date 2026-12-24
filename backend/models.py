"""Pydantic request and response models for the HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

AccountType = Literal["full", "app", "readonly"]
TableKind = Literal["table", "partitioned table"]
BackupJobKind = Literal["backup", "restore"]
BackupJobStatus = Literal["queued", "running", "succeeded", "failed"]
HealthCheckStatus = Literal["ok", "disabled", "error"]
CertificateStatus = Literal["ok", "warning", "expired", "missing", "error"]


class OkResponse(BaseModel):
    ok: bool


class ErrorResponse(BaseModel):
    detail: str


class LoginRequest(BaseModel):
    username: str
    password: str


class Database(BaseModel):
    name: str
    size_bytes: int
    connections: int


class CreateDatabaseRequest(BaseModel):
    name: str


class ManagedUser(BaseModel):
    username: str
    database: str
    account_type: AccountType
    is_owner: bool


class CreateUserRequest(BaseModel):
    username: str
    password: str
    database: str
    account_type: AccountType


class ResetPasswordRequest(BaseModel):
    password: str


class SetAccessRequest(BaseModel):
    account_type: AccountType


class AppConfig(BaseModel):
    enable_lan: bool
    enable_internal: bool
    enable_cloudflared: bool
    enable_network: bool
    cloudflared_host: str
    backup_enabled: bool


class DatabaseTable(BaseModel):
    name: str
    kind: TableKind
    estimated_rows: int | None
    column_count: int


class DatabaseSchema(BaseModel):
    name: str
    tables: list[DatabaseTable]


class DatabaseTables(BaseModel):
    schemas: list[DatabaseSchema]


class TableColumn(BaseModel):
    name: str
    type: str


class TablePreview(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    schema_name: str = Field(alias="schema")
    table: str
    kind: TableKind
    estimated_rows: int | None
    columns: list[TableColumn]
    rows: list[list[str | None]]
    has_more: bool
    truncated: bool


class BackupSchedule(BaseModel):
    interval_minutes: int
    keep: int
    encrypt: bool
    last_run_at: str | None
    last_attempt_at: str | None
    last_status: str | None
    last_error: str | None


class BackupConfig(BaseModel):
    enabled: bool
    encryption_available: bool
    schedules: dict[str, BackupSchedule]


class SavedBackupSchedule(BackupSchedule):
    database: str


class BackupScheduleRequest(BaseModel):
    interval_minutes: int = Field(ge=1)
    keep: int = Field(ge=1)
    encrypt: bool

    @field_validator("interval_minutes", mode="before")
    @classmethod
    def validate_interval_minutes(cls, value: object) -> int:
        message = "Backup interval must be a whole number of at least 1 minute"
        if isinstance(value, bool):
            raise ValueError(message)
        try:
            number = int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise ValueError(message) from None
        if isinstance(value, float) and not value.is_integer():
            raise ValueError(message)
        if str(value).strip() not in (str(number),):
            raise ValueError(message)
        if number < 1:
            raise ValueError(message)
        return number

    @field_validator("keep", mode="before")
    @classmethod
    def validate_keep(cls, value: object) -> int:
        message = "Backups to keep must be a whole number of at least 1"
        if isinstance(value, bool):
            raise ValueError(message)
        try:
            number = int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise ValueError(message) from None
        if isinstance(value, float) and not value.is_integer():
            raise ValueError(message)
        if str(value).strip() not in (str(number),):
            raise ValueError(message)
        if number < 1:
            raise ValueError(message)
        return number


class BackupJobResult(BaseModel):
    key: str | None = None
    content_id: str | None = None
    deduplicated: bool | None = None
    target_database: str | None = None


class BackupJob(BaseModel):
    id: str
    kind: BackupJobKind
    database: str
    status: BackupJobStatus
    phase: str
    created_at: str
    started_at: str | None
    finished_at: str | None
    processed_bytes: int
    total_bytes: int | None
    error: str | None
    result: BackupJobResult | None


class BackupObject(BaseModel):
    key: str
    filename: str
    content_id: str
    encrypted: bool
    size_bytes: int
    created_at: str


class BackupDatabaseSummary(BaseModel):
    database: str
    backup_count: int
    latest_backup_at: str
    total_size_bytes: int


class BackupDatabase(BaseModel):
    database: str
    backups: list[BackupObject]


class RestoreRequest(BaseModel):
    database: str
    key: str


class RestoreAsNewRequest(BaseModel):
    source_database: str
    key: str
    target_database: str


class S3Health(BaseModel):
    status: HealthCheckStatus
    bucket: str
    error: str | None


class BackupHealth(BaseModel):
    status: HealthCheckStatus
    backup_count: int | None
    total_size_bytes: int | None
    latest_backup_at: str | None
    error: str | None


class FailedSchedule(BaseModel):
    database: str
    last_attempt_at: str | None
    last_error: str | None


class SchedulesHealth(BaseModel):
    total: int
    failed: list[FailedSchedule]
    error: str | None


class CertificateHealth(BaseModel):
    status: CertificateStatus
    expires_at: str | None
    days_remaining: int | None
    error: str | None


class SystemHealth(BaseModel):
    checked_at: str
    s3: S3Health
    backups: BackupHealth
    schedules: SchedulesHealth
    certificate: CertificateHealth


class PgBouncerTuning(BaseModel):
    max_client_conn: int = Field(default=100, ge=1, le=100000)
    default_pool_size: int = Field(default=20, ge=1, le=10000)
    min_pool_size: int = Field(default=0, ge=0, le=10000)
    reserve_pool_size: int = Field(default=0, ge=0, le=10000)
    reserve_pool_timeout: int = Field(default=5, ge=0, le=3600)
    server_idle_timeout: int = Field(default=600, ge=0, le=86400)
    server_lifetime: int = Field(default=3600, ge=0, le=86400)
    query_wait_timeout: int = Field(default=120, ge=0, le=3600)

    @model_validator(mode="after")
    def validate_pool_sizes(self) -> PgBouncerTuning:
        if self.min_pool_size > self.default_pool_size:
            raise ValueError(
                "min_pool_size cannot be greater than default_pool_size"
            )
        return self
