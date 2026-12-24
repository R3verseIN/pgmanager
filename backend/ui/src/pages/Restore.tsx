import { useCallback, useEffect, useState } from "react";
import { ChevronRight, DatabaseBackup, RefreshCw } from "lucide-react";
import { Link } from "react-router-dom";

import {
  getBackupConfig,
  listBackupDatabases,
} from "../api/generated";
import type { BackupDatabaseSummary } from "../api/generated.schemas";
import BackupDisabledNotice from "../components/backup/BackupDisabledNotice";
import EmptyState from "../components/ui/EmptyState";
import ErrorState from "../components/ui/ErrorState";
import PageHeader from "../components/ui/PageHeader";
import { SkeletonRows } from "../components/ui/Skeleton";
import { useAuth } from "../lib/auth";
import { isUnauthorized, messageOf } from "../lib/errors";
import { backupCountLabel, formatDateTime } from "../lib/text";
import { btnSecondary, cardClass } from "../lib/ui";

export default function Restore() {
  const { expire } = useAuth();
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [databases, setDatabases] = useState<BackupDatabaseSummary[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const config = await getBackupConfig();
      setEnabled(config.enabled);
      setError(null);
      if (!config.enabled) {
        setDatabases([]);
        return;
      }
      // Backups are looked up directly in S3. Nothing here depends on the
      // databases that currently exist, so backups of deleted databases
      // remain restorable.
      setDatabases(await listBackupDatabases());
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

      {error !== null && databases === null && !loading && (
        <ErrorState message={error} onRetry={() => void load()} />
      )}

      {loading && databases === null && <SkeletonRows rows={3} />}

      {enabled === false && <BackupDisabledNotice />}

      {enabled === true && databases !== null && databases.length === 0 && (
        <EmptyState
          icon={DatabaseBackup}
          title="No backups found in S3"
          actionLabel="Refresh"
          onAction={() => void load()}
        />
      )}

      {enabled === true && databases !== null && databases.length > 0 && (
        <div className={`${cardClass} divide-y divide-white/[0.06] overflow-hidden`}>
          {databases.map((summary) => (
            <Link
              key={summary.database}
              to={`/restore/${encodeURIComponent(summary.database)}`}
              className="flex items-center gap-3.5 px-6 py-4 transition hover:bg-white/[0.02] focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
            >
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-accent/10 text-accent">
                <DatabaseBackup size={16} aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate font-mono text-[16px] font-medium text-zinc-100">
                  {summary.database}
                </p>
                <p className="mt-0.5 text-[14px] text-zinc-500">
                  {backupCountLabel(summary.backup_count)} · Last backup{" "}
                  {formatDateTime(summary.latest_backup_at)}
                </p>
              </div>
              <ChevronRight
                size={16}
                aria-hidden="true"
                className="shrink-0 text-zinc-600"
              />
            </Link>
          ))}
        </div>
      )}
    </>
  );
}
