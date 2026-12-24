import { useState, type FormEvent } from "react";

import { messageOf } from "../../../lib/errors";
import { useData } from "../../../lib/data";
import { btnPrimary, btnSecondary, inputClass } from "../../../lib/ui";
import Field from "../../ui/Field";
import { useToast } from "../../ui/Toast";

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
  const toast = useToast();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    onBusyChange(true);
    try {
      await createDatabase(name);
      onDone(name);
    } catch (cause) {
      toast.error(messageOf(cause));
    } finally {
      setBusy(false);
      onBusyChange(false);
    }
  }

  return (
    <form onSubmit={(event) => void onSubmit(event)} noValidate>
      <Field label="Database name" htmlFor="database-name">
        <input
          id="database-name"
          value={name}
          onChange={(event) => setName(event.target.value)}
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          disabled={busy}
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
        <button type="submit" className={btnPrimary} disabled={busy}>
          {busy ? "Creating…" : "Create database"}
        </button>
      </div>
    </form>
  );
}
