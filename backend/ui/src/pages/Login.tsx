import { useState, type FormEvent } from "react";
import { CircleAlert } from "lucide-react";

import { messageOf } from "../lib/errors";
import Field from "../components/ui/Field";
import { useAuth } from "../lib/auth";
import { btnPrimary, inputClass } from "../lib/ui";

export default function Login() {
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await login({ username: username.trim(), password });
    } catch (cause) {
      setError(messageOf(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen place-items-center bg-ink px-4 py-10">
      <div className="w-full max-w-[360px]">
        <div className="mb-7 flex justify-center">
          <img
            src="/logo.png"
            alt="pgmanager"
            width={96}
            height={96}
            className="h-24 w-24 object-contain"
          />
        </div>

        <form
          onSubmit={(event) => void onSubmit(event)}
          className="rounded-xl border border-white/[0.07] bg-panel px-6 py-6 shadow-[0_24px_64px_rgba(0,0,0,0.45)]"
        >
          {error !== null && (
            <div
              role="alert"
              className="mb-5 flex items-start gap-2.5 rounded-lg border border-red-400/20 bg-red-400/[0.07] px-3.5 py-3 text-[15px] leading-relaxed text-red-300"
            >
              <CircleAlert size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <div className="flex flex-col gap-4">
            <Field label="Username" htmlFor="login-username">
              <input
                id="login-username"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                autoComplete="username"
                autoFocus
                disabled={busy}
                className={inputClass}
              />
            </Field>
            <Field label="Password" htmlFor="login-password">
              <input
                id="login-password"
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="current-password"
                disabled={busy}
                className={inputClass}
              />
            </Field>
          </div>

          <button
            type="submit"
            className={`${btnPrimary} mt-6 w-full`}
            disabled={busy || username.trim() === "" || password === ""}
          >
            {busy ? "Logging in…" : "Log in"}
          </button>
        </form>
      </div>
    </div>
  );
}
