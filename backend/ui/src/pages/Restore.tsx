import { useCallback, useEffect, useState } from "react";
import { DatabaseBackup, RefreshCw, RotateCcw } from "lucide-react";
import { useNavigate } from "react-router-dom";

import {
  getBackupConfig,
  isUnauthorized,
  listBackups,
  messageOf,
  restoreBackup,
  type BackupDatabase,
  type BackupObject,
} from "../api";
import ConfirmDialog from "../components/ConfirmDialog";
import EmptyState from "../components/EmptyState";
import ErrorState from "../components/ErrorState";
import PageHeader from "../components/PageHeader";
import { SkeletonRows } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useAuth } from "../lib/auth";
import { useData } from "../lib/data";
import { formatBytes, formatDateTime } from "../lib/text";
import { btnSecondary, cardClass } from "../lib/ui";

interface PendingRestore {
  database: string;
  backup: BackupObject;
}

export default function Restore() {
  const toast = useToast();
  const navigate = useNavigate();
  const { expire } = useAuth();
  const { refresh } = useData();
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [groups, setGroups] = useState<BackupDatabase[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingRestore | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const config = await getBackupConfig();
      setEnabled(config.enabled);
      setError(null);
      if (!config.enabled) {
        setGroups([]);
        return;
      }
      // Backups are looked up directly in S3. Nothing here depends on the
      // databases that currently exist, so backups of deleted databases
      // remain restorable.
      setGroups(await listBackups());
    } catch (cause) {
      if (isUnauthorized(cause)) {
        expire();
      } else {
        setError(messageOf(cause));
      }
    } finally {
      setLoading(false);
    }
  }, [expire]);

  useEffect(() => {
    void load();
  }, [load]);

  async function confirmRestore() {
    if (pending === null || busy) return;
    setBusy(true);
    try {
      await restoreBackup(pending.database, pending.backup.key);
      const database = pending.database;
      setPending(null);
      toast.success(`Database ${database} restored.`);
      await refresh();
      navigate(`/databases/${encodeURIComponent(database)}`);
    } catch (cause) {
      if (isUnauthorized(cause)) expire();
      else toast.error(messageOf(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Restore"
        actions={
          <button
            type="button"
            className={btnSecondary}
            onClick={() => void load()}
            disabled={loading}
          >
            <RefreshCw size={15} aria-hidden="true" />
            Refresh
          </button>
        }
      />

      {error !== null && groups === null && !loading && (
        <ErrorState message={error} onRetry={() => void load()} />
      )}

      {loading && groups === null && <SkeletonRows rows={3} />}

      {enabled === false && (
        <div className={`${cardClass} px-6 py-5`}>
          <h2 className="text-[16px] font-semibold tracking-tight text-zinc-50">
            S3 backups are not configured
          </h2>
          <p className="mt-2 text-[14px] leading-relaxed text-zinc-400">
            Backups are disabled because S3 is not configured in{" "}
            <code className="font-mono text-zinc-200">.env</code>. Set{" "}
            <code className="font-mono text-zinc-200">S3_BUCKET</code>,{" "}
            <code className="font-mono text-zinc-200">S3_REGION</code>,{" "}
            <code className="font-mono text-zinc-200">S3_ACCESS_KEY_ID</code> and{" "}
            <code className="font-mono text-zinc-200">S3_SECRET_ACCESS_KEY</code>,
            then restart the app.
          </p>
        </div>
      )}

      {enabled === true && groups !== null && groups.length === 0 && (
        <EmptyState
          icon={DatabaseBackup}
          title="No backups found in S3"
          actionLabel="Refresh"
          onAction={() => void load()}
        />
      )}

      {enabled === true &&
        groups !== null &&
        groups.map((group) => (
          <section
            key={group.database}
            aria-label={`Backups of ${group.database}`}
            className={`${cardClass} mb-6 overflow-hidden`}
          >
            <div className="flex items-center justify-between border-b border-white/[0.06] px-6 py-4">
              <h2 className="font-mono text-[16px] font-semibold tracking-tight text-zinc-50">
                {group.database}
              </h2>
              <span className="text-[13px] text-zinc-500">
                {group.backups.length === 1
                  ? "1 backup"
                  : `${group.backups.length} backups`}
              </span>
            </div>
            <div className="divide-y divide-white/[0.06]">
              {group.backups.map((backup) => (
                <div
                  key={backup.key}
                  className="flex flex-wrap items-center gap-x-4 gap-y-2 px-6 py-3.5"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-mono text-[14px] text-zinc-200">
                      {backup.filename}
                    </p>
                    <p className="mt-0.5 text-[13px] text-zinc-500">
                      {formatDateTime(backup.created_at)} ·{" "}
                      {formatBytes(backup.size_bytes)}
                    </p>
                  </div>
                  <button
                    type="button"
                    className={btnSecondary}
                    onClick={() =>
                      setPending({ database: group.database, backup })
                    }
                    aria-label={`Restore ${backup.filename} into ${group.database}`}
                  >
                    <RotateCcw size={14} aria-hidden="true" />
                    Restore
                  </button>
                </div>
              ))}
            </div>
          </section>
        ))}

      {pending !== null && (
        <ConfirmDialog
          title="Restore backup?"
          description={
            <>
              Restoring{" "}
              <code className="font-mono text-zinc-200">{pending.backup.filename}</code>{" "}
              will create database{" "}
              <code className="font-mono text-zinc-200">{pending.database}</code> if
              it does not exist, or replace its current contents. This cannot be
              undone.
            </>
          }
          confirmLabel="Restore database"
          requireText={pending.database}
          busy={busy}
          onCancel={() => setPending(null)}
          onConfirm={() => void confirmRestore()}
        />
      )}
    </>
  );
}
