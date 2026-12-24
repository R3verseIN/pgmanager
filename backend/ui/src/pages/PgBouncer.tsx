import { useCallback, useEffect, useState, type FormEvent } from "react";
import { RefreshCw, Save } from "lucide-react";

import {
  getPgBouncerTuning,
  savePgBouncerTuning,
} from "../api/generated";
import type { PgBouncerTuning } from "../api/generated.schemas";
import { useAuth } from "../lib/auth";
import { isUnauthorized, messageOf } from "../lib/errors";
import { btnPrimary, btnSecondary, cardClass, inputClass } from "../lib/ui";
import ErrorState from "../components/ui/ErrorState";
import Field from "../components/ui/Field";
import PageHeader from "../components/ui/PageHeader";
import { useToast } from "../components/ui/Toast";

interface FormState {
  max_client_conn: string;
  default_pool_size: string;
  min_pool_size: string;
  reserve_pool_size: string;
  reserve_pool_timeout: string;
  server_idle_timeout: string;
  server_lifetime: string;
  query_wait_timeout: string;
}

const FIELDS: {
  name: keyof FormState;
  label: string;
  hint: string;
}[] = [
  {
    name: "max_client_conn",
    label: "Max client connections",
    hint: "Maximum simultaneous clients accepted by PgBouncer.",
  },
  {
    name: "default_pool_size",
    label: "Default pool size",
    hint: "Server connections allowed per user/database pair.",
  },
  {
    name: "min_pool_size",
    label: "Minimum pool size",
    hint: "Idle server connections kept ready. Must not exceed default pool size.",
  },
  {
    name: "reserve_pool_size",
    label: "Reserve pool size",
    hint: "Extra server connections allowed during bursts.",
  },
  {
    name: "reserve_pool_timeout",
    label: "Reserve pool timeout (seconds)",
    hint: "Seconds a client waits before using the reserve pool.",
  },
  {
    name: "server_idle_timeout",
    label: "Server idle timeout (seconds)",
    hint: "Close idle server connections after this many seconds; 0 disables.",
  },
  {
    name: "server_lifetime",
    label: "Server lifetime (seconds)",
    hint: "Maximum age of a server connection; 0 closes after one use.",
  },
  {
    name: "query_wait_timeout",
    label: "Query wait timeout (seconds)",
    hint: "Maximum time a query may wait for a server connection; 0 disables.",
  },
];

function toForm(tuning: PgBouncerTuning): FormState {
  return {
    max_client_conn: String(tuning.max_client_conn),
    default_pool_size: String(tuning.default_pool_size),
    min_pool_size: String(tuning.min_pool_size),
    reserve_pool_size: String(tuning.reserve_pool_size),
    reserve_pool_timeout: String(tuning.reserve_pool_timeout),
    server_idle_timeout: String(tuning.server_idle_timeout),
    server_lifetime: String(tuning.server_lifetime),
    query_wait_timeout: String(tuning.query_wait_timeout),
  };
}

function parseField(raw: string): number {
  return raw.trim() === "" ? Number.NaN : Number(raw);
}

function toPayload(form: FormState): PgBouncerTuning {
  return {
    max_client_conn: parseField(form.max_client_conn),
    default_pool_size: parseField(form.default_pool_size),
    min_pool_size: parseField(form.min_pool_size),
    reserve_pool_size: parseField(form.reserve_pool_size),
    reserve_pool_timeout: parseField(form.reserve_pool_timeout),
    server_idle_timeout: parseField(form.server_idle_timeout),
    server_lifetime: parseField(form.server_lifetime),
    query_wait_timeout: parseField(form.query_wait_timeout),
  };
}

export default function PgBouncer() {
  const { expire } = useAuth();
  const toast = useToast();
  const [form, setForm] = useState<FormState | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setForm(toForm(await getPgBouncerTuning()));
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

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (form === null || saving) return;
    setSaving(true);
    try {
      const saved = await savePgBouncerTuning(toPayload(form));
      setForm(toForm(saved));
      toast.success("PgBouncer tuning saved.");
    } catch (cause) {
      if (isUnauthorized(cause)) expire();
      else toast.error(messageOf(cause));
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <PageHeader
        title="PgBouncer"
        actions={
          <button
            type="button"
            className={btnSecondary}
            disabled={loading}
            onClick={() => void load()}
          >
            <RefreshCw size={15} aria-hidden="true" />
            Refresh
          </button>
        }
      />

      {error !== null && form === null && !loading && (
        <ErrorState message={error} onRetry={() => void load()} />
      )}

      {form === null && loading && (
        <div className={`${cardClass} h-64 animate-pulse`} aria-hidden="true" />
      )}

      {form !== null && (
        <section aria-label="PgBouncer tuning" className={`${cardClass} overflow-hidden`}>
          <div className="border-b border-white/[0.06] px-6 py-4">
            <h2 className="text-[18px] font-semibold tracking-tight text-zinc-50">
              Tuning
            </h2>
          </div>
          <form onSubmit={(event) => void handleSave(event)} noValidate>
            <div className="grid max-w-4xl gap-5 px-6 py-5 sm:grid-cols-2">
              {FIELDS.map((field) => (
                <Field
                  key={field.name}
                  label={field.label}
                  htmlFor={`pgbouncer-${field.name}`}
                  hint={field.hint}
                >
                  <input
                    id={`pgbouncer-${field.name}`}
                    type="text"
                    inputMode="numeric"
                    value={form[field.name]}
                    onChange={(event) =>
                      setForm((current) =>
                        current === null
                          ? current
                          : { ...current, [field.name]: event.target.value },
                      )
                    }
                    disabled={saving}
                    className={`${inputClass} font-mono`}
                  />
                </Field>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-3 border-t border-white/[0.06] px-6 py-4">
              <button type="submit" className={btnPrimary} disabled={saving}>
                <Save size={15} aria-hidden="true" />
                {saving ? "Saving…" : "Save tuning"}
              </button>
              <p className="text-[13px] leading-relaxed text-zinc-500">
                Applied with PgBouncer RELOAD. Existing connections stay open;
                new connections use the updated limits.
              </p>
            </div>
          </form>
        </section>
      )}
    </>
  );
}
