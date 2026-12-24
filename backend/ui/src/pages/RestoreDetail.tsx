import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  Copy,
  DatabaseBackup,
  Lock,
  RefreshCw,
  RotateCcw,
} from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";

import {
  getBackupConfig,
  listDatabaseBackups,
  restoreBackup,
  restoreBackupAsNew,
} from "../api/generated";
import type {
  BackupDatabase,
  BackupJob,
  BackupObject,
} from "../api/generated.schemas";
import BackupDisabledNotice from "../components/backup/BackupDisabledNotice";
import CloneRestoreDialog from "../components/backup/CloneRestoreDialog";
import ConfirmDialog from "../components/ui/ConfirmDialog";
import ErrorState from "../components/ui/ErrorState";
import JobProgress from "../components/backup/JobProgress";
import { SkeletonRows } from "../components/ui/Skeleton";
import { useToast } from "../components/ui/Toast";
import { useAuth } from "../lib/auth";
import { isUnauthorized, messageOf } from "../lib/errors";
import { useBackupJob } from "../hooks/useBackupJob";
import { useData } from "../lib/data";
import { backupCountLabel, formatBytes, formatDateTime } from "../lib/text";
import { btnGhost, btnSecondary, cardClass } from "../lib/ui";

import InlineCode from "../components/ui/InlineCode";
export default function RestoreDetail() {
  const { name = "" } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const { expire } = useAuth();
  const { refresh } = useData();
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [encryptionAvailable, setEncryptionAvailable] = useState(true);
  const [details, setDetails] = useState<BackupDatabase | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<BackupObject | null>(null);
  const [clonePending, setClonePending] = useState<BackupObject | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const config = await getBackupConfig();
      setEnabled(config.enabled);
      setEncryptionAvailable(config.encryption_available);
      setError(null);
      if (!config.enabled) {
        setDetails(null);
        return;
      }
      setDetails(await listDatabaseBackups(name));
    } catch (cause) {
      if (isUnauthorized(cause)) {
        expire();
      } else {
        setError(messageOf(cause));
      }
    } finally {
      setLoading(false);
    }
  }, [name, expire]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleJobSettled = useCallback(
    async (job: BackupJob) => {
      if (job.status === "failed") {
        toast.error(job.error ?? "Restore failed.");
        await load();
        await refresh();
        return;
      }
      const target = job.result?.target_database ?? name;
      toast.success(`Database ${target} restored.`);
      await refresh();
      navigate(`/databases/${encodeURIComponent(target)}`);
    },
    [load, name, navigate, refresh, toast],
  );

  const restoreJob = useBackupJob(name, "restore", {
    onSettled: handleJobSettled,
    onUnauthorized: expire,
  });

  async function confirmRestore() {
    if (pending === null || busy || restoreJob.active) return;
    setBusy(true);
    try {
      const job = await restoreBackup({ database: name, key: pending.key });
      setPending(null);
      restoreJob.startJob(job);
    } catch (cause) {
      if (isUnauthorized(cause)) expire();
      else toast.error(messageOf(cause));
    } finally {
      setBusy(false);
    }
  }

  async function confirmClone(target: string) {
    if (clonePending === null || busy || restoreJob.active) return;
    setBusy(true);
    try {
      const job = await restoreBackupAsNew({
        source_database: name,
        key: clonePending.key,
        target_database: target,
      });
      setClonePending(null);
      restoreJob.startJob(job);
    } catch (cause) {
      if (isUnauthorized(cause)) expire();
      else toast.error(messageOf(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="mb-6">
        <Link to="/restore" className={`${btnGhost} mb-4`}>
          <ArrowLeft size={15} aria-hidden="true" />
          Back to restore
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-lg bg-accent/10 text-accent">
              <DatabaseBackup size={20} aria-hidden="true" />
            </span>
            <div>
              <h1 className="font-mono text-[22px] leading-tight font-semibold tracking-tight text-zinc-50">
                {name}
              </h1>
              <p className="mt-0.5 text-[14px] text-zinc-500">
                {details !== null
                  ? backupCountLabel(details.backups.length)
                  : "Backups in S3"}
              </p>
            </div>
          </div>
          <button
            type="button"
            className={btnSecondary}
            onClick={() => void load()}
            disabled={loading}
          >
            <RefreshCw size={15} aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      <JobProgress
        job={restoreJob.job}
        pollError={restoreJob.pollError}
        onDismiss={restoreJob.clearJob}
      />

      {loading && details === null && enabled !== false && <SkeletonRows rows={3} />}

      {enabled === false && <BackupDisabledNotice />}

      {error !== null && details === null && !loading && enabled !== false && (
        <ErrorState message={error} onRetry={() => void load()} />
      )}

      {details !== null &&
        !encryptionAvailable &&
        details.backups.some((backup) => backup.encrypted) && (
          <p
            role="alert"
            className="mb-4 rounded-lg border border-red-400/25 bg-red-400/[0.06] px-4 py-3 text-[13px] text-red-200"
          >
            BACKUP_ENCRYPTION_KEY is not set. Encrypted backups cannot be
            restored.
          </p>
        )}

      {details !== null && (
        <section
          aria-label={`Backups of ${name}`}
          className={`${cardClass} overflow-hidden`}
        >
          <div className="flex items-center justify-between border-b border-white/[0.06] px-6 py-4">
            <h2 className="flex items-center gap-2 text-[18px] font-semibold tracking-tight text-zinc-50">
              <DatabaseBackup size={15} aria-hidden="true" />
              Backups
            </h2>
            <span className="text-[13px] text-zinc-500">
              {backupCountLabel(details.backups.length)}
            </span>
          </div>
          <div className="divide-y divide-white/[0.06]">
            {details.backups.map((backup) => (
              <div
                key={backup.key}
                className="flex flex-wrap items-center gap-x-4 gap-y-2 px-6 py-3.5"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex min-w-0 items-center gap-2">
                    <p className="min-w-0 truncate font-mono text-[14px] text-zinc-200">
                      {backup.filename}
                    </p>
                    {backup.encrypted && (
                      <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-white/10 px-2 py-0.5 text-[10px] font-medium text-zinc-400">
                        <Lock size={10} aria-hidden="true" />
                        Encrypted
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 text-[13px] text-zinc-500">
                    {formatDateTime(backup.created_at)} ·{" "}
                    {formatBytes(backup.size_bytes)}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    className={btnGhost}
                    onClick={() => setClonePending(backup)}
                    disabled={busy || restoreJob.active}
                    aria-label={`Restore ${backup.filename} as a new database`}
                  >
                    <Copy size={14} aria-hidden="true" />
                    Restore as new
                  </button>
                  <button
                    type="button"
                    className={btnSecondary}
                    onClick={() => setPending(backup)}
                    disabled={busy || restoreJob.active}
                    aria-label={`Restore ${backup.filename} into ${name}`}
                  >
                    <RotateCcw size={14} aria-hidden="true" />
                    Restore
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {pending !== null && (
        <ConfirmDialog
          title="Restore backup?"
          description={
            <>
              Restoring{" "}
              <InlineCode>{pending.filename}</InlineCode>{" "}
              will terminate active connections and create or replace database{" "}
              <InlineCode>{name}</InlineCode>. This
              cannot be undone.
            </>
          }
          confirmLabel="Restore database"
          requireText={name}
          busy={busy}
          onCancel={() => setPending(null)}
          onConfirm={() => void confirmRestore()}
        />
      )}

      {clonePending !== null && (
        <CloneRestoreDialog
          sourceDatabase={name}
          filename={clonePending.filename}
          busy={busy}
          onCancel={() => setClonePending(null)}
          onConfirm={(target) => void confirmClone(target)}
        />
      )}
    </>
  );
}
