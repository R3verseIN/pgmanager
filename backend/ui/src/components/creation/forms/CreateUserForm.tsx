import { useState, type FormEvent } from "react";
import {
  ChevronDown,
  Database,
  Eye,
  EyeOff,
  KeyRound,
} from "lucide-react";

import type { CreateUserRequestAccountType } from "../../../api/generated.schemas";
import { messageOf } from "../../../lib/errors";
import type { AccountCredentials } from "../../../lib/account";
import { useData } from "../../../lib/data";
import { generatePassword } from "../../../lib/password";
import { btnPrimary, btnSecondary, inputClass, selectClass } from "../../../lib/ui";
import Field from "../../ui/Field";
import { SkeletonRows } from "../../ui/Skeleton";
import { useToast } from "../../ui/Toast";

interface CreateUserFormProps {
  presetDatabase: string | undefined;
  lockDatabase?: boolean;
  onDone: (credentials: AccountCredentials) => void;
  onCancel: () => void;
  onBusyChange: (busy: boolean) => void;
  onSwitchToCreateDatabase: () => void;
}

export default function CreateUserForm({
  presetDatabase,
  lockDatabase = false,
  onDone,
  onCancel,
  onBusyChange,
  onSwitchToCreateDatabase,
}: CreateUserFormProps) {
  const { databases, createUser } = useData();
  const toast = useToast();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [database, setDatabase] = useState(presetDatabase ?? "");
  const [accountType, setAccountType] =
    useState<CreateUserRequestAccountType>("full");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);

  if (databases === null) {
    return <SkeletonRows rows={2} />;
  }

  if (databases.length === 0) {
    return (
      <div>
        <p className="text-[15px] leading-relaxed text-zinc-400">
          Create a database first. Accounts need a database to connect to.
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

  const databaseLocked = lockDatabase && presetDatabase !== undefined;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;

    setBusy(true);
    onBusyChange(true);
    try {
      await createUser({ username, password, database, account_type: accountType });
      onDone({ username, database, password });
    } catch (cause) {
      toast.error(messageOf(cause));
    } finally {
      setBusy(false);
      onBusyChange(false);
    }
  }

  return (
    <form onSubmit={(event) => void onSubmit(event)} noValidate>
      <div className="flex flex-col gap-5">
        <Field label="Username" htmlFor="user-name">
          <input
            id="user-name"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            disabled={busy}
            className={`${inputClass} font-mono`}
          />
        </Field>

        <Field
          label="Password"
          htmlFor="user-password"
          hint="You can reset this password later if you lose it."
        >
          <div className="flex gap-2">
            <div className="relative min-w-0 flex-1">
              <input
                id="user-password"
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="new-password"
                disabled={busy}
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
              onClick={() => setPassword(generatePassword())}
            >
              <KeyRound size={14} aria-hidden="true" />
              Generate
            </button>
          </div>
        </Field>

        <Field
          label="Database"
          htmlFor="user-database"
          hint={
            databaseLocked
              ? "This account will be created for this database."
              : undefined
          }
        >
          <div className="relative">
            <select
              id="user-database"
              value={database}
              onChange={(event) => setDatabase(event.target.value)}
              disabled={busy || databaseLocked}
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

        <Field
          label="Account type"
          htmlFor="user-type"
          hint={
            accountType === "full"
              ? "Full access, including creating and changing tables."
              : accountType === "app"
                ? "Read and write data."
                : "Read data only."
          }
        >
          <div className="relative">
            <select
              id="user-type"
              value={accountType}
              onChange={(event) =>
                setAccountType(event.target.value as CreateUserRequestAccountType)
              }
              disabled={busy}
              className={selectClass}
            >
              <option value="full">Full access</option>
              <option value="app">App access</option>
              <option value="readonly">Read-only</option>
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
          {busy ? "Creating…" : "Create account"}
        </button>
      </div>
    </form>
  );
}
