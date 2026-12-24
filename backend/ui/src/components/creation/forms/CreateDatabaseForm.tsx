import { useState, type FormEvent } from "react";
import { CircleAlert } from "lucide-react";

import { messageOf } from "../../../lib/errors";
import { useData } from "../../../lib/data";
import { btnPrimary, btnSecondary, inputClass } from "../../../lib/ui";
import Field from "../../ui/Field";

const NAME_PATTERN = /^[A-Za-z_][A-Za-z0-9_-]*$/;
const RESERVED = new Set(["postgres", "template0", "template1", "pgmanager"]);

function validateName(raw: string): string | null {
  const value = raw.trim();
  if (value === "") return "Enter a database name.";
  if (!NAME_PATTERN.test(value)) {
    return "Start with a letter or underscore. Then use letters, numbers, underscores or hyphens.";
  }
  if (RESERVED.has(value)) {
    return `${value} is reserved and cannot be used.`;
  }
  return null;
}

interface CreateDatabaseFormProps {
  onDone: (name: string) => void;
  onCancel: () => void;
  onBusyChange: (busy: boolean) => void;
}

export default function CreateDatabaseForm({
  onDone,
  onCancel,
  onBusyChange,
}: CreateDatabaseFormProps) {
  const { createDatabase } = useData();
  const [name, setName] = useState("");
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const value = name.trim();
    const validationError = validateName(value);
    setFieldError(validationError);
    setServerError(null);
    if (validationError !== null) return;

    setBusy(true);
    onBusyChange(true);
    try {
      await createDatabase(value);
      onDone(value);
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
          className="mb-5 flex items-start gap-2.5 rounded-lg border border-red-400/20 bg-red-400/[0.07] px-3.5 py-3 text-[15px] leading-relaxed text-red-300"
        >
          <CircleAlert size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
          <span>{serverError}</span>
        </div>
      )}

      <Field
        label="Database name"
        htmlFor="database-name"
        hint="Reserved: postgres, template0, template1, pgmanager."
        error={fieldError}
      >
        <input
          id="database-name"
          value={name}
          onChange={(event) => {
            setName(event.target.value);
            if (fieldError !== null) setFieldError(validateName(event.target.value));
          }}
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          disabled={busy}
          aria-invalid={fieldError !== null}
          className={`${inputClass} font-mono`}
        />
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
        <button
          type="submit"
          className={btnPrimary}
          disabled={busy || name.trim() === ""}
        >
          {busy ? "Creating…" : "Create database"}
        </button>
      </div>
    </form>
  );
}
