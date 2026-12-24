import { useId, useState, type ReactNode } from "react";
import { TriangleAlert } from "lucide-react";

import Overlay from "./Overlay";
import { btnDangerSolid, btnSecondary, inputClass } from "../../lib/ui";

interface ConfirmDialogProps {
  title: string;
  description: ReactNode;
  confirmLabel: string;
  busy: boolean;
  requireText?: string;
  onConfirm: () => void;
  onCancel: () => void;
}

export default function ConfirmDialog({
  title,
  description,
  confirmLabel,
  busy,
  requireText,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const [typed, setTyped] = useState("");
  const titleId = useId();
  const descriptionId = useId();
  const inputId = useId();

  const close = () => {
    if (!busy) onCancel();
  };

  const canConfirm = !busy && (requireText === undefined || typed === requireText);

  return (
    <Overlay
      onClose={close}
      labelledBy={titleId}
      describedBy={descriptionId}
      wrapperClassName="grid place-items-center overflow-y-auto p-4"
      panelClassName="anim-dialog-in w-full max-w-[440px] rounded-xl border border-white/10 bg-panel p-6 shadow-[0_24px_64px_rgba(0,0,0,0.6)]"
    >
      <div className="flex items-start gap-3.5">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-red-400/10 text-red-400">
          <TriangleAlert size={17} aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h2
            id={titleId}
            className="text-[15px] font-semibold tracking-tight text-zinc-50"
          >
            {title}
          </h2>
          <div id={descriptionId} className="mt-1.5 text-[15px] leading-relaxed text-zinc-400">
            {description}
          </div>
        </div>
      </div>

      {requireText !== undefined && (
        <div className="mt-5">
          <label htmlFor={inputId} className="text-[15px] text-zinc-300">
            Type{" "}
            <code className="font-mono text-[15px] text-zinc-100">{requireText}</code>{" "}
            to confirm
          </label>
          <input
            id={inputId}
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            className={`${inputClass} mt-2 font-mono`}
            onKeyDown={(event) => {
              if (event.key === "Enter" && canConfirm) {
                event.preventDefault();
                onConfirm();
              }
            }}
          />
        </div>
      )}

      <div className="mt-6 flex justify-end gap-2">
        <button
          type="button"
          className={btnSecondary}
          onClick={close}
          disabled={busy}
        >
          Cancel
        </button>
        <button
          type="button"
          className={btnDangerSolid}
          onClick={onConfirm}
          disabled={!canConfirm}
        >
          {busy ? "Working…" : confirmLabel}
        </button>
      </div>
    </Overlay>
  );
}
