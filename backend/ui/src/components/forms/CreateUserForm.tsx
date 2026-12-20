import { useState, type FormEvent } from "react";
import {
  ChevronDown,
  CircleAlert,
  Database,
  Eye,
  EyeOff,
  KeyRound,
} from "lucide-react";

import { messageOf } from "../../api";
import { useData } from "../../lib/data";
import { btnPrimary, btnSecondary, inputClass, selectClass } from "../../lib/ui";
import Field from "../Field";
import { SkeletonRows } from "../Skeleton";

const NAME_PATTERN = /^[A-Za-z_][A-Za-z0-9_-]*$/;
const PASSWORD_ALPHABET =
  "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!@#$%^&*()-_=+";

function validateName(raw: string, label: string): string | null {
  const value = raw.trim();
  if (value === "") return `Enter a ${label}.`;
  if (!NAME_PATTERN.test(value)) {
    return "Start with a letter or underscore. Then use letters, numbers, underscores or hyphens.";
  }
  return null;
}

function generatePassword(length = 20): string {
  const bytes = new Uint32Array(length);
  crypto.getRandomValues(bytes);
  let password = "";
  for (const value of bytes) {
    password += PASSWORD_ALPHABET.charAt(value % PASSWORD_ALPHABET.length);
  }
  return password;
}

interface CreateUserFormProps {
  presetDatabase: string | undefined;
  onDone: (username: string, database: string) => void;
  onCancel: () => void;
  onBusyChange: (busy: boolean) => void;
  onSwitchToCreateDatabase: () => void;
}

export default function CreateUserForm({
  presetDatabase,
  onDone,
  onCancel,
  onBusyChange,
  onSwitchToCreateDatabase,
}: CreateUserFormProps) {
  const { databases, createUser } = useData();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [database, setDatabase] = useState(presetDatabase ?? "");
  const [showPassword, setShowPassword] = useState(false);
  const [usernameError, setUsernameError] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [databaseError, setDatabaseError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (databases === null) {
    return <SkeletonRows rows={2} />;
  }

  if (databases.length === 0) {
    return (
      <div>
        <p className="text-[13px] leading-relaxed text-zinc-400">
          A user needs a database to connect to. There are no databases yet.
        </p>
        <div className="mt-5 flex justify-end">
          <button
            type="button"
            className={btnPrimary}
            onClick={onSwitchToCreateDatabase}
          >
            <Database size={15} aria-hidden="true" />
            New database
          </button>
        </div>
      </div>
    );
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;

    const nextUsernameError = validateName(username, "username");
    const nextPasswordError = password === "" ? "Enter a password." : null;
    const nextDatabaseError = database === "" ? "Select a database." : null;
    setUsernameError(nextUsernameError);
    setPasswordError(nextPasswordError);
    setDatabaseError(nextDatabaseError);
    setServerError(null);
    if (
      nextUsernameError !== null ||
      nextPasswordError !== null ||
      nextDatabaseError !== null
    ) {
      return;
    }

    setBusy(true);
    onBusyChange(true);
    try {
      const value = username.trim();
      await createUser({ username: value, password, database });
      onDone(value, database);
    } catch (cause) {
      setServerError(messageOf(cause));
    } finally {
      setBusy(false);
      onBusyChange(false);
    }
  }

  return (
    <form onSubmit={(event) => void onSubmit(event)} noValidate>
      {serverError !== null && (
        <div
          role="alert"
          className="mb-5 flex items-start gap-2.5 rounded-lg border border-red-400/20 bg-red-400/[0.07] px-3.5 py-3 text-[13px] leading-relaxed text-red-300"
        >
          <CircleAlert size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
          <span>{serverError}</span>
        </div>
      )}

      <div className="flex flex-col gap-5">
        <Field
          label="Username"
          htmlFor="user-name"
          error={usernameError}
        >
          <input
            id="user-name"
            value={username}
            onChange={(event) => {
              setUsername(event.target.value);
              if (usernameError !== null) {
                setUsernameError(validateName(event.target.value, "username"));
              }
            }}
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            disabled={busy}
            aria-invalid={usernameError !== null}
            className={`${inputClass} font-mono`}
          />
        </Field>

        <Field
          label="Password"
          htmlFor="user-password"
          hint="This password is shown only while you create the user. It cannot be retrieved later."
          error={passwordError}
        >
          <div className="flex gap-2">
            <div className="relative min-w-0 flex-1">
              <input
                id="user-password"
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

        <Field label="Database" htmlFor="user-database" error={databaseError}>
          <div className="relative">
            <select
              id="user-database"
              value={database}
              onChange={(event) => {
                setDatabase(event.target.value);
                if (event.target.value !== "") setDatabaseError(null);
              }}
              disabled={busy}
              aria-invalid={databaseError !== null}
              className={`${selectClass} font-mono`}
            >
              <option value="" disabled>
                Select a database
              </option>
              {databases.map((item) => (
                <option key={item.name} value={item.name}>
                  {item.name}
                </option>
              ))}
            </select>
            <ChevronDown
              size={15}
              aria-hidden="true"
              className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-zinc-500"
            />
          </div>
        </Field>
      </div>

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
          {busy ? "Creating…" : "Create user"}
        </button>
      </div>
    </form>
  );
}
