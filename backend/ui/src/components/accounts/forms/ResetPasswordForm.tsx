import { useState, type FormEvent } from "react";
import { CircleAlert, Eye, EyeOff, KeyRound } from "lucide-react";

import { messageOf } from "../../../lib/errors";
import type { AccountCredentials } from "../../../lib/account";
import { useData } from "../../../lib/data";
import { generatePassword } from "../../../lib/password";
import { btnPrimary, btnSecondary, inputClass } from "../../../lib/ui";
import Field from "../../ui/Field";

interface ResetPasswordFormProps {
  username: string;
  database: string;
  onDone: (credentials: AccountCredentials) => void;
  onCancel: () => void;
  onBusyChange: (busy: boolean) => void;
}

export default function ResetPasswordForm({
  username,
  database,
  onDone,
  onCancel,
  onBusyChange,
}: ResetPasswordFormProps) {
  const { resetUserPassword } = useData();
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;

    const nextPasswordError = password === "" ? "Enter a new password." : null;
    setPasswordError(nextPasswordError);
    setServerError(null);
    if (nextPasswordError !== null) return;

    setBusy(true);
    onBusyChange(true);
    try {
      await resetUserPassword(username, password);
      onDone({ username, database, password });
    } catch (cause) {
      setServerError(messageOf(cause));
    } finally {
      setBusy(false);
      onBusyChange(false);
    }
  }

  return (
    <form onSubmit={(event) => void onSubmit(event)} noValidate>
      <p className="mb-5 text-[15px] leading-relaxed text-zinc-400">
        Set a new password for{" "}
        <code className="font-mono text-zinc-200">{username}</code> on{" "}
        <code className="font-mono text-zinc-200">{database}</code>. Existing
        connections stay open; new connections will need the new password.
      </p>

      {serverError !== null && (
        <div
          role="alert"
          className="mb-5 flex items-start gap-2.5 rounded-lg border border-red-400/20 bg-red-400/[0.07] px-3.5 py-3 text-[15px] leading-relaxed text-red-300"
        >
          <CircleAlert size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
          <span>{serverError}</span>
        </div>
      )}

      <Field label="New password" htmlFor="reset-password" error={passwordError}>
        <div className="flex gap-2">
          <div className="relative min-w-0 flex-1">
            <input
              id="reset-password"
              type={showPassword ? "text" : "password"}
              value={password}
              onChange={(event) => {
                setPassword(event.target.value);
                if (passwordError !== null && event.target.value !== "") {
                  setPasswordError(null);
                }
              }}
              autoComplete="new-password"
              disabled={busy}
              aria-invalid={passwordError !== null}
              className={`${inputClass} pr-10 font-mono`}
            />
            <button
              type="button"
              aria-label={showPassword ? "Hide password" : "Show password"}
              aria-pressed={showPassword}
              disabled={busy}
              onClick={() => setShowPassword((current) => !current)}
              className="absolute top-1/2 right-1 inline-flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-md text-zinc-500 transition hover:bg-white/[0.06] hover:text-zinc-100 focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-40"
            >
              {showPassword ? (
                <EyeOff size={15} aria-hidden="true" />
              ) : (
                <Eye size={15} aria-hidden="true" />
              )}
            </button>
          </div>
          <button
            type="button"
            className={btnSecondary}
            disabled={busy}
            onClick={() => {
              setPassword(generatePassword());
              setPasswordError(null);
            }}
          >
            <KeyRound size={14} aria-hidden="true" />
            Generate
          </button>
        </div>
      </Field>

      <div className="mt-7 flex justify-end gap-2">
        <button
          type="button"
          className={btnSecondary}
          onClick={onCancel}
          disabled={busy}
        >
          Cancel
        </button>
        <button type="submit" className={btnPrimary} disabled={busy}>
          {busy ? "Resetting…" : "Reset password"}
        </button>
      </div>
    </form>
  );
}
