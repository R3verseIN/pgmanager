import { useCallback, useEffect, useState } from "react";
import { DatabaseBackup, Lock, Play, Save, Trash2 } from "lucide-react";

import {
  deleteBackupSchedule,
  getBackupConfig,
  runBackupNow,
  saveBackupSchedule,
} from "../../api/generated";
import type {
  BackupConfig,
  BackupJob,
  BackupSchedule,
} from "../../api/generated.schemas";
import { useAuth } from "../../lib/auth";
import { isUnauthorized, messageOf } from "../../lib/errors";
import { useBackupJob } from "../../hooks/useBackupJob";
import { formatDateTime } from "../../lib/text";
import { btnGhost, btnPrimary, btnSecondary, cardClass, inputClass } from "../../lib/ui";
import ErrorState from "../ui/ErrorState";
import Field from "../ui/Field";
import JobProgress from "./JobProgress";
import { useToast } from "../ui/Toast";

type BusyAction = "save" | "delete" | "run" | null;

export default function BackupSection({ database }: { database: string }) {
  const toast = useToast();
  const { expire } = useAuth();
  const [config, setConfig] = useState<BackupConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [intervalInput, setIntervalInput] = useState("60");
  const [keepInput, setKeepInput] = useState("100");
  const [encryptInput, setEncryptInput] = useState(false);
  const [busy, setBusy] = useState<BusyAction>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const next = await getBackupConfig();
      setConfig(next);
      setError(null);
      const schedule = next.schedules[database];
      setIntervalInput(String(schedule?.interval_minutes ?? 60));
      setKeepInput(String(schedule?.keep ?? 100));
      setEncryptInput(schedule?.encrypt ?? false);
    } catch (cause) {
      if (isUnauthorized(cause)) {
        expire();
      } else {
        setError(messageOf(cause));
      }
    } finally {
      setLoading(false);
    }
  }, [database, expire]);

  useEffect(() => {
    void load();
  }, [load]);

  const schedule: BackupSchedule | undefined = config?.schedules[database];

  const handleJobSettled = useCallback(
    async (job: BackupJob) => {
      if (job.status === "failed") {
        toast.error(job.error ?? "Backup failed.");
        return;
      }
      const result = job.result;
      if (result?.deduplicated === true) {
        toast.success("Database is unchanged; existing backup kept.");
      } else {
        const key = result?.key ?? "";
        toast.success(`Backup created: ${key.split("/").pop() ?? key}`);
      }
      await load();
    },
    [load, toast],
  );

  const backupJob = useBackupJob(database, "backup", {
    onSettled: handleJobSettled,
    onUnauthorized: expire,
  });

  async function handleSave(event: React.FormEvent) {
    event.preventDefault();
    if (busy !== null) return;
    const interval = Number(intervalInput);
    const keep = Number(keepInput);
    if (!Number.isInteger(interval) || interval < 1) {
      toast.error("Enter a backup interval of 1 minute or more.");
      return;
    }
    if (!Number.isInteger(keep) || keep < 1) {
      toast.error("Enter a retention count of 1 or more.");
      return;
    }
    setBusy("save");
    try {
      const { database: _savedDatabase, ...entry } = await saveBackupSchedule(
        database,
        {
          interval_minutes: interval,
          keep,
          encrypt: encryptInput,
        },
      );
      setConfig((current) =>
        current === null
          ? current
          : { ...current, schedules: { ...current.schedules, [database]: entry } },
      );
      toast.success(`Backup schedule saved for ${database}.`);
    } catch (cause) {
      if (isUnauthorized(cause)) expire();
      else toast.error(messageOf(cause));
    } finally {
      setBusy(null);
    }
  }

  async function handleDelete() {
    if (busy !== null) return;
    setBusy("delete");
    try {
      await deleteBackupSchedule(database);
      setConfig((current) => {
        if (current === null) return current;
        const schedules = { ...current.schedules };
        delete schedules[database];
        return { ...current, schedules };
      });
      setIntervalInput("60");
      setKeepInput("100");
      setEncryptInput(false);
      toast.success(`Backup schedule removed for ${database}. S3 backups are kept.`);
    } catch (cause) {
      if (isUnauthorized(cause)) expire();
      else toast.error(messageOf(cause));
    } finally {
      setBusy(null);
    }
  }

  async function handleRunNow() {
    if (busy !== null || backupJob.active) return;
    setBusy("run");
    try {
      const job = await runBackupNow(database);
      backupJob.startJob(job);
    } catch (cause) {
      if (isUnauthorized(cause)) expire();
      else toast.error(messageOf(cause));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section aria-label="Backup" className={`${cardClass} overflow-hidden`}>
      <div className="flex items-center justify-between border-b border-white/[0.06] px-6 py-4">
        <h2 className="flex items-center gap-2 text-[18px] font-semibold tracking-tight text-zinc-50">
          <DatabaseBackup size={15} aria-hidden="true" />
          Backup
        </h2>
      </div>

      <div className="px-6 py-5">
        {loading && config === null && (
          <p className="text-[14px] text-zinc-500">Loading backup settings…</p>
        )}

        {error !== null && config === null && (
          <ErrorState message={error} onRetry={() => void load()} />
        )}

        {config !== null && !config.enabled && (
          <p className="text-[14px] leading-relaxed text-zinc-400">
            Backups are disabled because S3 is not configured in{" "}
            <code className="font-mono text-zinc-200">.env</code>. Set{" "}
            <code className="font-mono text-zinc-200">S3_BUCKET</code>,{" "}
            <code className="font-mono text-zinc-200">S3_REGION</code>,{" "}
            <code className="font-mono text-zinc-200">S3_ACCESS_KEY_ID</code> and{" "}
            <code className="font-mono text-zinc-200">S3_SECRET_ACCESS_KEY</code>,
            then restart the app.
          </p>
        )}

        {config !== null && config.enabled && (
          <>
            {schedule !== undefined && (
              <div className="mb-5 text-[14px] leading-relaxed text-zinc-400">
                <p>
                  Runs every {schedule.interval_minutes} minutes and keeps the
                  last {schedule.keep} backups in S3.{" "}
                  {schedule.encrypt ? "Encrypted." : "Unencrypted."}
                </p>
                <p className="mt-1">
                  Last backup:{" "}
                  {schedule.last_run_at !== null
                    ? formatDateTime(schedule.last_run_at)
                    : "never"}
                </p>
                {schedule.last_status === "failed" && schedule.last_error !== null && (
                  <p className="mt-1 break-words text-red-400" role="alert">
                    Last attempt failed: {schedule.last_error}
                  </p>
                )}
              </div>
            )}

            <form onSubmit={(event) => void handleSave(event)}>
              <div className="grid max-w-2xl gap-4 sm:grid-cols-2">
                <Field
                  label="Backup interval (minutes)"
                  htmlFor="backup-interval"
                  hint="How often this database is backed up to S3."
                >
                  <input
                    id="backup-interval"
                    type="number"
                    min={1}
                    step={1}
                    inputMode="numeric"
                    value={intervalInput}
                    onChange={(event) => setIntervalInput(event.target.value)}
                    className={inputClass}
                    disabled={busy !== null}
                  />
                </Field>
                <Field
                  label="Backups to keep"
                  htmlFor="backup-keep"
                  hint="Older backups in S3 are deleted beyond this count."
                >
                  <input
                    id="backup-keep"
                    type="number"
                    min={1}
                    step={1}
                    inputMode="numeric"
                    value={keepInput}
                    onChange={(event) => setKeepInput(event.target.value)}
                    className={inputClass}
                    disabled={busy !== null}
                  />
                </Field>
              </div>

              <div className="mt-4 max-w-2xl">
                <label className="flex items-start gap-2.5 text-[14px] text-zinc-200">
                  <input
                    type="checkbox"
                    checked={encryptInput}
                    onChange={(event) => setEncryptInput(event.target.checked)}
                    disabled={busy !== null || !config.encryption_available}
                    className="mt-0.5 h-4 w-4 accent-accent disabled:opacity-40"
                  />
                  <span className="flex items-center gap-1.5 font-medium">
                    <Lock size={14} aria-hidden="true" />
                    Encrypt backups
                  </span>
                </label>
                <p className="mt-1.5 pl-6 text-[13px] leading-relaxed text-zinc-500">
                  {config.encryption_available
                    ? "Encrypted backups require BACKUP_ENCRYPTION_KEY to restore. Changing the key makes existing encrypted backups unreadable."
                    : "Set BACKUP_ENCRYPTION_KEY in .env to enable backup encryption."}
                </p>
                {schedule?.encrypt === true && !config.encryption_available && (
                  <p className="mt-1.5 pl-6 text-[13px] text-red-400" role="alert">
                    BACKUP_ENCRYPTION_KEY is missing. Backups for this database
                    will fail until it is set.
                  </p>
                )}
              </div>

              <div className="mt-5 flex flex-wrap gap-2">
                <button type="submit" className={btnPrimary} disabled={busy !== null}>
                  <Save size={15} aria-hidden="true" />
                  {busy === "save"
                    ? "Saving…"
                    : schedule !== undefined
                      ? "Update schedule"
                      : "Save schedule"}
                </button>
                {schedule !== undefined && (
                  <>
                    <button
                      type="button"
                      className={btnSecondary}
                      onClick={() => void handleRunNow()}
                      disabled={busy !== null || backupJob.active}
                    >
                      <Play size={15} aria-hidden="true" />
                      {backupJob.active ? "Backing up…" : "Backup now"}
                    </button>
                    <button
                      type="button"
                      className={btnGhost}
                      onClick={() => void handleDelete()}
                      disabled={busy !== null}
                    >
                      <Trash2 size={15} aria-hidden="true" />
                      {busy === "delete" ? "Removing…" : "Remove schedule"}
                    </button>
                  </>
                )}
              </div>
            </form>

            <JobProgress
              job={backupJob.job}
              pollError={backupJob.pollError}
              onDismiss={backupJob.clearJob}
            />

            <p className="mt-5 text-[13px] leading-relaxed text-zinc-500">
              Backups are stored in S3. Scheduled runs skip the upload when the
              database content is unchanged. Restores are available from the
              Restore page, even if this database no longer exists.
            </p>
          </>
        )}
      </div>
    </section>
  );
}
