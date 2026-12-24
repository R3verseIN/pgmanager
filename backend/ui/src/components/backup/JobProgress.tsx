import { CircleAlert, LoaderCircle } from "lucide-react";

import type { BackupJob } from "../../api/generated.schemas";
import { formatBytes } from "../../lib/text";

const PHASE_LABELS: Record<string, string> = {
  queued: "Queued",
  starting: "Starting",
  dumping: "Dumping database",
  comparing: "Comparing with latest backup",
  uploading: "Uploading backup",
  pruning: "Pruning old backups",
  downloading: "Downloading backup",
  verifying: "Verifying checksum",
  restoring: "Restoring database",
  finalizing: "Finalizing restore",
  done: "Completed",
};

interface JobProgressProps {
  job: BackupJob | null;
  pollError: string | null;
  onDismiss: () => void;
}

export default function JobProgress({
  job,
  pollError,
  onDismiss,
}: JobProgressProps) {
  if (job === null && pollError === null) return null;

  const failed = job?.status === "failed";
  const active = job?.status === "queued" || job?.status === "running";
  const label =
    job === null
      ? ""
      : job.phase === "failed"
        ? "Operation"
        : (PHASE_LABELS[job.phase] ?? job.phase.replace(/_/g, " "));
  const percent =
    job !== null && job.total_bytes !== null && job.total_bytes > 0
      ? Math.min(100, Math.max(0, (job.processed_bytes / job.total_bytes) * 100))
      : null;

  return (
    <div
      role={failed || pollError !== null ? "alert" : "status"}
      aria-live="polite"
      className={`mt-5 rounded-lg border px-4 py-3 text-[14px] ${
        failed || pollError !== null
          ? "border-red-400/25 bg-red-400/[0.06] text-red-200"
          : "border-accent/20 bg-accent/[0.05] text-zinc-200"
      }`}
    >
      {pollError !== null && (
        <p className="break-words">{pollError}</p>
      )}

      {job !== null && (
        <div className={pollError !== null ? "mt-2" : undefined}>
          <div className="flex items-center gap-2">
            {failed ? (
              <CircleAlert size={15} aria-hidden="true" className="shrink-0" />
            ) : active ? (
              <LoaderCircle
                size={15}
                aria-hidden="true"
                className="shrink-0 animate-spin"
              />
            ) : null}
            <span className="font-medium">
              {failed
                ? job.phase === "failed"
                  ? "Operation failed before starting"
                  : `Failed during: ${label}`
                : label}
            </span>
          </div>

          {failed && job.error !== null && (
            <p className="mt-1.5 break-words text-red-300">{job.error}</p>
          )}

          {active && job.processed_bytes > 0 && (
            <p className="mt-1.5 font-mono text-[13px] text-zinc-400">
              {job.total_bytes !== null
                ? `${formatBytes(job.processed_bytes)} / ${formatBytes(job.total_bytes)}`
                : `${formatBytes(job.processed_bytes)} processed`}
              {percent !== null ? ` · ${percent.toFixed(0)}%` : ""}
            </p>
          )}

          {active && percent !== null && (
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/10">
              <div
                className="h-full rounded-full bg-accent transition-[width] duration-500"
                style={{ width: `${percent}%` }}
              />
            </div>
          )}
        </div>
      )}

      {(failed || pollError !== null) && (
        <button
          type="button"
          className="mt-2 text-[13px] text-zinc-400 underline underline-offset-2 transition hover:text-zinc-200"
          onClick={onDismiss}
        >
          Dismiss
        </button>
      )}
    </div>
  );
}
