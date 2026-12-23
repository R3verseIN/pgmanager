export interface Database {
  name: string;
}

export type AccountType = "full" | "app" | "readonly";

export interface ManagedUser {
  username: string;
  database: string;
  account_type: AccountType;
}

export class HttpError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "HttpError";
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    const body: unknown = await response.json();
    if (typeof body !== "object" || body === null || !("detail" in body)) {
      throw new HttpError(
        response.status,
        "The server returned an unexpected error response.",
      );
    }
    throw new HttpError(
      response.status,
      String((body as { detail: unknown }).detail),
    );
  }

  return (await response.json()) as T;
}

export function messageOf(cause: unknown): string {
  return cause instanceof Error ? cause.message : String(cause);
}

export function isUnauthorized(cause: unknown): boolean {
  return cause instanceof HttpError && cause.status === 401;
}

export interface Credentials {
  username: string;
  password: string;
}

export function login(credentials: Credentials): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(credentials),
  });
}

export function logout(): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>("/api/auth/logout", { method: "POST" });
}

export function getSession(): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>("/api/auth/session");
}

export interface AppConfig {
  enable_lan: boolean;
  enable_internal: boolean;
  enable_cloudflared: boolean;
  enable_network: boolean;
  cloudflared_host: string | null;
  backup_enabled: boolean;
}

export function getConfig(): Promise<AppConfig> {
  return request<AppConfig>("/api/config");
}

export function listDatabases(): Promise<Database[]> {
  return request<Database[]>("/api/databases");
}

export function listUsers(): Promise<ManagedUser[]> {
  return request<ManagedUser[]>("/api/users");
}

export function createDatabase(name: string): Promise<void> {
  return request<void>("/api/databases", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export function deleteDatabase(name: string): Promise<void> {
  return request<void>(`/api/databases/${encodeURIComponent(name)}`, {
    method: "DELETE",
  });
}

export type TableKind = "table" | "partitioned table";

export interface DatabaseTable {
  name: string;
  kind: TableKind;
  estimated_rows: number | null;
  column_count: number;
}

export interface DatabaseSchema {
  name: string;
  tables: DatabaseTable[];
}

export interface DatabaseTables {
  schemas: DatabaseSchema[];
}

export interface TableColumn {
  name: string;
  type: string;
}

export interface TablePreview {
  schema: string;
  table: string;
  kind: TableKind;
  estimated_rows: number | null;
  columns: TableColumn[];
  rows: (string | null)[][];
  has_more: boolean;
  truncated: boolean;
}

export function listDatabaseTables(database: string): Promise<DatabaseTables> {
  return request<DatabaseTables>(
    `/api/databases/${encodeURIComponent(database)}/tables`,
  );
}

export function previewDatabaseTable(
  database: string,
  schema: string,
  table: string,
): Promise<TablePreview> {
  const params = new URLSearchParams({ schema, table });
  return request<TablePreview>(
    `/api/databases/${encodeURIComponent(database)}/table?${params.toString()}`,
  );
}

export interface NewUser {
  username: string;
  password: string;
  database: string;
  account_type: AccountType;
}

export function createUser(user: NewUser): Promise<void> {
  return request<void>("/api/users", {
    method: "POST",
    body: JSON.stringify(user),
  });
}

export function resetUserPassword(username: string, password: string): Promise<void> {
  return request<void>(`/api/users/${encodeURIComponent(username)}/password`, {
    method: "PATCH",
    body: JSON.stringify({ password }),
  });
}

export function deleteUser(username: string): Promise<void> {
  return request<void>(`/api/users/${encodeURIComponent(username)}`, {
    method: "DELETE",
  });
}

export function setFullAccess(username: string): Promise<void> {
  return request<void>(`/api/users/${encodeURIComponent(username)}/access`, {
    method: "PATCH",
    body: JSON.stringify({ account_type: "full" }),
  });
}

export interface BackupSchedule {
  interval_minutes: number;
  keep: number;
  last_run_at: string | null;
  last_attempt_at: string | null;
  last_status: string | null;
  last_error: string | null;
}

export interface BackupConfig {
  enabled: boolean;
  schedules: Record<string, BackupSchedule>;
}

export function getBackupConfig(): Promise<BackupConfig> {
  return request<BackupConfig>("/api/backups/config");
}

export function saveBackupSchedule(
  database: string,
  intervalMinutes: number,
  keep: number,
): Promise<BackupSchedule & { database: string }> {
  return request<BackupSchedule & { database: string }>(
    `/api/backups/schedules/${encodeURIComponent(database)}`,
    {
      method: "PUT",
      body: JSON.stringify({ interval_minutes: intervalMinutes, keep }),
    },
  );
}

export function deleteBackupSchedule(database: string): Promise<void> {
  return request<void>(
    `/api/backups/schedules/${encodeURIComponent(database)}`,
    { method: "DELETE" },
  );
}

export type BackupJobStatus = "queued" | "running" | "succeeded" | "failed";
export type BackupJobKind = "backup" | "restore";

export interface BackupJob {
  id: string;
  kind: BackupJobKind;
  database: string;
  status: BackupJobStatus;
  phase: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  processed_bytes: number;
  total_bytes: number | null;
  error: string | null;
  result: {
    key?: string;
    sha256?: string;
    deduplicated?: boolean;
  } | null;
}

export function runBackupNow(database: string): Promise<BackupJob> {
  return request<BackupJob>(
    `/api/backups/schedules/${encodeURIComponent(database)}/run`,
    { method: "POST" },
  );
}

export function restoreBackup(database: string, key: string): Promise<BackupJob> {
  return request<BackupJob>("/api/backups/restore", {
    method: "POST",
    body: JSON.stringify({ database, key }),
  });
}

export function getBackupJob(jobId: string): Promise<BackupJob> {
  return request<BackupJob>(
    `/api/backups/jobs/${encodeURIComponent(jobId)}`,
  );
}

export function listBackupJobs(
  database: string,
  activeOnly: boolean,
): Promise<BackupJob[]> {
  const params = new URLSearchParams({ database, active: String(activeOnly) });
  return request<BackupJob[]>(`/api/backups/jobs?${params.toString()}`);
}

export interface BackupObject {
  key: string;
  filename: string;
  sha256: string;
  size_bytes: number;
  created_at: string;
}

export interface BackupDatabaseSummary {
  database: string;
  backup_count: number;
  latest_backup_at: string;
  total_size_bytes: number;
}

export interface BackupDatabase {
  database: string;
  backups: BackupObject[];
}

export function listBackupDatabases(): Promise<BackupDatabaseSummary[]> {
  return request<BackupDatabaseSummary[]>("/api/backups");
}

export function listDatabaseBackups(database: string): Promise<BackupDatabase> {
  return request<BackupDatabase>(`/api/backups/${encodeURIComponent(database)}`);
}
