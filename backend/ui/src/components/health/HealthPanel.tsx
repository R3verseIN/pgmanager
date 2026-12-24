import { useCallback, useEffect, useState, type ReactNode } from "react";
import {
  Cloud,
  DatabaseBackup,
  RefreshCw,
  ShieldCheck,
  TriangleAlert,
} from "lucide-react";
import { Link } from "react-router-dom";

import { getHealthStatus } from "../../api/generated";
import type { SystemHealth } from "../../api/generated.schemas";
import { useAuth } from "../../lib/auth";
import { isUnauthorized, messageOf } from "../../lib/errors";
import { formatBytes, formatDateTime } from "../../lib/text";
import { cardClass, iconBtn } from "../../lib/ui";
import ErrorState from "../ui/ErrorState";

function statusTone(status: string): string {
  if (status === "ok") return "border-emerald-400/20 bg-emerald-400/[0.08] text-emerald-300";
  if (status === "warning") return "border-amber-400/20 bg-amber-400/[0.08] text-amber-300";
  if (status === "disabled") return "border-white/10 bg-white/[0.05] text-zinc-400";
  return "border-red-400/20 bg-red-400/[0.08] text-red-300";
}

function StatusPill({ status, label }: { status: string; label: string }) {
  return (
    <span
      className={`shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-medium ${statusTone(status)}`}
    >
      {label}
    </span>
  );
}

function HealthCard({
  title,
  status,
  statusLabel,
  icon,
  children,
}: {
  title: string;
  status: string;
  statusLabel: string;
  icon: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className={`${cardClass} flex flex-col px-5 py-4`}>
      <div className="flex items-start justify-between gap-3">
        <h3 className="flex items-center gap-2 text-[14px] font-medium text-zinc-300">
          {icon}
          {title}
        </h3>
        <StatusPill status={status} label={statusLabel} />
      </div>
      <div className="mt-3 min-w-0 flex-1 text-[14px] leading-relaxed text-zinc-400">
        {children}
      </div>
    </div>
  );
}

function CertificateCard({ health }: { health: SystemHealth["certificate"] }) {
  const labels = {
    ok: "Valid",
    warning: "Expiring",
    expired: "Expired",
    missing: "Missing",
    error: "Error",
  } as const;
  const days = health.days_remaining;
  return (
    <HealthCard
      title="TLS certificate"
      status={health.status}
      statusLabel={labels[health.status]}
      icon={<ShieldCheck size={15} aria-hidden="true" />}
    >
      {health.expires_at !== null ? (
        <>
          <p className="text-zinc-200">Expires {formatDateTime(health.expires_at)}</p>
          {days !== null && (
            <p className={days <= 30 ? "text-amber-300" : undefined}>
              {days >= 0 ? `${days} days remaining` : `Expired ${Math.abs(days)} days ago`}
            </p>
          )}
        </>
      ) : (
        <p className="break-words text-red-300">{health.error ?? "Certificate unavailable"}</p>
      )}
    </HealthCard>
  );
}

export default function HealthPanel() {
  const { expire } = useAuth();
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setHealth(await getHealthStatus());
      setError(null);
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
    <section aria-label="System health" className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-[16px] font-semibold tracking-tight text-zinc-200">
          System health
        </h2>
        <div className="flex items-center gap-2">
          {health !== null && (
            <span className="hidden text-[12px] text-zinc-600 sm:inline">
              Checked {formatDateTime(health.checked_at)}
            </span>
          )}
          <button
            type="button"
            className={iconBtn}
            aria-label="Refresh system health"
            title="Refresh system health"
            disabled={loading}
            onClick={() => void load()}
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={loading ? "animate-spin" : ""}
            />
          </button>
        </div>
      </div>

      {health === null && loading && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-hidden="true">
          {Array.from({ length: 4 }, (_, index) => (
            <div key={index} className={`${cardClass} h-32 animate-pulse`} />
          ))}
        </div>
      )}

      {health === null && error !== null && !loading && (
        <ErrorState message={error} onRetry={() => void load()} />
      )}

      {health !== null && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <HealthCard
              title="S3 connectivity"
              status={health.s3.status}
              statusLabel={
                health.s3.status === "ok"
                  ? "Connected"
                  : health.s3.status === "disabled"
                    ? "Disabled"
                    : "Unreachable"
              }
              icon={<Cloud size={15} aria-hidden="true" />}
            >
              {health.s3.status === "ok" && (
                <p className="truncate font-mono text-zinc-200">{health.s3.bucket}</p>
              )}
              {health.s3.status === "disabled" && <p>S3 is not configured in .env.</p>}
              {health.s3.status === "error" && (
                <p className="break-words text-red-300">{health.s3.error}</p>
              )}
            </HealthCard>

            <HealthCard
              title="Backup storage"
              status={health.backups.status}
              statusLabel={
                health.backups.status === "ok"
                  ? "Available"
                  : health.backups.status === "disabled"
                    ? "Disabled"
                    : "Unavailable"
              }
              icon={<DatabaseBackup size={15} aria-hidden="true" />}
            >
              {health.backups.status === "ok" && (
                <>
                  <p className="text-zinc-200">
                    {health.backups.backup_count ?? 0} backups ·{" "}
                    {formatBytes(health.backups.total_size_bytes ?? 0)}
                  </p>
                  <p className="mt-1 text-zinc-500">
                    Latest:{" "}
                    {health.backups.latest_backup_at !== null
                      ? formatDateTime(health.backups.latest_backup_at)
                      : "never"}
                  </p>
                </>
              )}
              {health.backups.status === "disabled" && <p>Backups are disabled.</p>}
              {health.backups.status === "error" && (
                <p className="break-words text-red-300">{health.backups.error}</p>
              )}
            </HealthCard>

            <HealthCard
              title="Backup schedules"
              status={
                health.schedules.error !== null
                  ? "error"
                  : health.schedules.failed.length > 0
                    ? "warning"
                    : "ok"
              }
              statusLabel={
                health.schedules.error !== null
                  ? "Error"
                  : health.schedules.failed.length > 0
                    ? `${health.schedules.failed.length} failing`
                    : `${health.schedules.total} active`
              }
              icon={<DatabaseBackup size={15} aria-hidden="true" />}
            >
              {health.schedules.error !== null ? (
                <p className="break-words text-red-300">{health.schedules.error}</p>
              ) : health.schedules.total === 0 ? (
                <p>No backup schedules configured.</p>
              ) : health.schedules.failed.length === 0 ? (
                <p>All schedules are healthy.</p>
              ) : (
                <p className="text-amber-300">
                  {health.schedules.failed.length} of {health.schedules.total} schedules failed.
                </p>
              )}
            </HealthCard>

            <CertificateCard health={health.certificate} />
          </div>

          {health.schedules.failed.length > 0 && (
            <div className={`${cardClass} overflow-hidden`}>
              <div className="flex items-center gap-2 border-b border-white/[0.06] px-5 py-3 text-[14px] font-medium text-amber-300">
                <TriangleAlert size={15} aria-hidden="true" />
                Failed backup schedules
              </div>
              <ul className="divide-y divide-white/[0.06]">
                {health.schedules.failed.map((schedule) => (
                  <li key={schedule.database} className="px-5 py-3">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <Link
                        to={`/databases/${encodeURIComponent(schedule.database)}?tab=backup`}
                        className="font-mono text-[14px] text-zinc-200 transition hover:text-accent"
                      >
                        {schedule.database}
                      </Link>
                      {schedule.last_attempt_at !== null && (
                        <span className="text-[13px] text-zinc-500">
                          {formatDateTime(schedule.last_attempt_at)}
                        </span>
                      )}
                    </div>
                    {schedule.last_error !== null && (
                      <p className="mt-1 break-words text-[13px] text-red-300">
                        {schedule.last_error}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  );
}
