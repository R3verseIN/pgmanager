import { useId, useState, type FormEvent } from "react";

import { btnPrimary, btnSecondary, inputClass } from "../../lib/ui";
import Dialog from "../ui/Dialog";
import InlineCode from "../ui/InlineCode";

interface CloneRestoreDialogProps {
  sourceDatabase: string;
  filename: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: (targetDatabase: string) => void;
}

export default function CloneRestoreDialog({
  sourceDatabase,
  filename,
  busy,
  onCancel,
  onConfirm,
}: CloneRestoreDialogProps) {
  const [target, setTarget] = useState("");
  const titleId = useId();
  const descriptionId = useId();
  const inputId = useId();

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    onConfirm(target);
  }

  return (
    <Dialog
      labelledBy={titleId}
      describedBy={descriptionId}
      busy={busy}
      maxWidthClassName="max-w-[460px]"
      onClose={onCancel}
    >
      <h2 id={titleId} className="text-[15px] font-semibold tracking-tight text-zinc-50">
        Restore as new database
      </h2>
      <div
        id={descriptionId}
        className="mt-1.5 min-w-0 text-[15px] leading-relaxed text-zinc-400"
      >
        <p>
          Restore <InlineCode>{filename}</InlineCode> into a new database.{" "}
          <InlineCode>{sourceDatabase}</InlineCode> stays untouched and no
          accounts are copied.
        </p>
      </div>

      <form onSubmit={onSubmit} className="mt-5 min-w-0" noValidate>
        <label htmlFor={inputId} className="text-[15px] text-zinc-300">
          New database name
        </label>
        <input
          id={inputId}
          value={target}
          onChange={(event) => setTarget(event.target.value)}
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          autoFocus
          disabled={busy}
          className={`${inputClass} mt-2 font-mono`}
        />

        <div className="mt-6 flex flex-wrap justify-end gap-2">
          <button
            type="button"
            className={btnSecondary}
            onClick={onCancel}
            disabled={busy}
          >
            Cancel
          </button>
          <button type="submit" className={btnPrimary} disabled={busy}>
            {busy ? "Working…" : "Restore as new database"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
