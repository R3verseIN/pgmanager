import { useCallback, useEffect, useRef, useState } from "react";

import {
  getBackupJob,
  listBackupJobs,
} from "../api/generated";
import type {
  BackupJob,
  BackupJobKind,
} from "../api/generated.schemas";
import { isNotFound, isUnauthorized, messageOf } from "../lib/errors";

interface UseBackupJobOptions {
  onSettled: (job: BackupJob) => void | Promise<void>;
  onUnauthorized: () => void;
}

const POLL_INTERVAL_MS = 1000;
const RETRY_INTERVAL_MS = 2000;

export function useBackupJob(
  database: string,
  kind: BackupJobKind,
  { onSettled, onUnauthorized }: UseBackupJobOptions,
) {
  const [job, setJob] = useState<BackupJob | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [loadingActive, setLoadingActive] = useState(true);
  const [trackedId, setTrackedId] = useState<string | null>(null);

  const onSettledRef = useRef(onSettled);
  const onUnauthorizedRef = useRef(onUnauthorized);
  const startedLocallyRef = useRef(false);

  useEffect(() => {
    onSettledRef.current = onSettled;
    onUnauthorizedRef.current = onUnauthorized;
  }, [onSettled, onUnauthorized]);

  useEffect(() => {
    startedLocallyRef.current = false;
    setJob(null);
    setPollError(null);
    setTrackedId(null);
    let cancelled = false;
    setLoadingActive(true);
    listBackupJobs({ database, active: true })
      .then((jobs) => {
        if (cancelled || startedLocallyRef.current) return;
        const active = jobs.find((item) => item.kind === kind);
        if (active !== undefined) {
          setJob(active);
          setTrackedId(active.id);
        }
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        if (isUnauthorized(cause)) {
          onUnauthorizedRef.current();
          return;
        }
        setPollError(`Cannot check active operations: ${messageOf(cause)}`);
      })
      .finally(() => {
        if (!cancelled) setLoadingActive(false);
      });
    return () => {
      cancelled = true;
    };
  }, [database, kind]);

  useEffect(() => {
    if (trackedId === null) return;
    let cancelled = false;
    let timer: number | undefined;

    async function poll() {
      try {
        const next = await getBackupJob(trackedId as string);
        if (cancelled) return;
        setJob(next);
        setPollError(null);
        if (next.status === "queued" || next.status === "running") {
          timer = window.setTimeout(() => void poll(), POLL_INTERVAL_MS);
        } else {
          setTrackedId(null);
          try {
            await onSettledRef.current(next);
          } catch (cause) {
            if (!cancelled) setPollError(messageOf(cause));
          }
          if (!cancelled && next.status === "succeeded") {
            setJob(null);
          }
        }
      } catch (cause) {
        if (cancelled) return;
        if (isUnauthorized(cause)) {
          setTrackedId(null);
          onUnauthorizedRef.current();
          return;
        }
        if (isNotFound(cause)) {
          setTrackedId(null);
          setPollError(messageOf(cause));
          return;
        }
        setPollError(
          `Connection lost while checking progress; retrying (${messageOf(cause)}).`,
        );
        timer = window.setTimeout(() => void poll(), RETRY_INTERVAL_MS);
      }
    }

    void poll();
    return () => {
      cancelled = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [trackedId]);

  const startJob = useCallback((next: BackupJob) => {
    startedLocallyRef.current = true;
    setPollError(null);
    setJob(next);
    setTrackedId(next.id);
  }, []);

  const clearJob = useCallback(() => {
    setJob(null);
    setPollError(null);
    setTrackedId(null);
  }, []);

  const active =
    job !== null && (job.status === "queued" || job.status === "running");

  return {
    job,
    pollError,
    loadingActive,
    active,
    startJob,
    clearJob,
  };
}
