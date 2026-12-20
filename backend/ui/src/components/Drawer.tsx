import type { ReactNode } from "react";
import { X } from "lucide-react";

import Overlay from "./Overlay";

interface DrawerProps {
  title: string;
  description: string;
  busy: boolean;
  onClose: () => void;
  children: ReactNode;
}

export default function Drawer({
  title,
  description,
  busy,
  onClose,
  children,
}: DrawerProps) {
  const close = () => {
    if (!busy) onClose();
  };

  return (
    <Overlay
      onClose={close}
      labelledBy="drawer-title"
      describedBy="drawer-description"
      wrapperClassName="flex justify-end"
      panelClassName="anim-drawer-in flex h-full w-full max-w-[440px] flex-col border-l border-white/10 bg-panel shadow-[-24px_0_64px_rgba(0,0,0,0.5)]"
    >
      <div className="flex items-start justify-between gap-4 border-b border-white/[0.06] px-6 py-5">
        <div className="min-w-0">
          <h2
            id="drawer-title"
            className="text-[16px] font-semibold tracking-tight text-zinc-50"
          >
            {title}
          </h2>
          <p id="drawer-description" className="mt-1 text-[13px] text-zinc-400">
            {description}
          </p>
        </div>
        <button
          type="button"
          aria-label="Close"
          disabled={busy}
          onClick={close}
          className="-mr-1 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-zinc-500 transition hover:bg-white/[0.06] hover:text-zinc-100 focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-40"
        >
          <X size={16} aria-hidden="true" />
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">{children}</div>
    </Overlay>
  );
}
