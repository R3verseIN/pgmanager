import { useId, useState, type FormEvent } from "react";

import { btnPrimary, btnSecondary, inputClass } from "../../lib/ui";
import Overlay from "../ui/Overlay";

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

  const close = () => {
    if (!busy) onCancel();
  };

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    onConfirm(target);
  }

  return (
    <Overlay
      onClose={close}
      labelledBy={titleId}
      describedBy={descriptionId}
      wrapperClassName="grid place-items-center overflow-y-auto p-4"
      panelClassName="anim-dialog-in w-full max-w-[460px] rounded-xl border border-white/10 bg-panel p-6 shadow-[0_24px_64px_rgba(0,0,0,0.6)]"
    >
      <h2 id={titleId} className="text-[15px] font-semibold tracking-tight text-zinc-50">
        Restore as new database
      </h2>
      <div id={descriptionId} className="mt-1.5 text-[15px] leading-relaxed text-zinc-400">
        <p>
          Restore{" "}
          <code className="font-mono text-zinc-200">{filename}</code> into a new
          database.{" "}
          <code className="font-mono text-zinc-200">{sourceDatabase}</code> stays
          untouched and no accounts are copied.
        </p>
      </div>

      <form onSubmit={onSubmit} className="mt-5" noValidate>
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

        <div className="mt-6 flex justify-end gap-2">
          <button
            type="button"
            className={btnSecondary}
            onClick={close}
            disabled={busy}
          >
            Cancel
          </button>
          <button type="submit" className={btnPrimary} disabled={busy}>
            {busy ? "Working…" : "Restore as new database"}
          </button>
        </div>
      </form>
    </Overlay>
  );
}
