import type { ReactNode } from "react";

import Overlay from "./Overlay";

interface DialogProps {
  labelledBy: string;
  describedBy?: string;
  busy?: boolean;
  maxWidthClassName?: string;
  onClose: () => void;
  children: ReactNode;
}

export default function Dialog({
  labelledBy,
  describedBy,
  busy = false,
  maxWidthClassName = "max-w-[440px]",
  onClose,
  children,
}: DialogProps) {
  return (
    <Overlay
      onClose={() => {
        if (!busy) onClose();
      }}
      labelledBy={labelledBy}
      describedBy={describedBy}
      wrapperClassName="grid place-items-center overflow-y-auto p-4"
      panelClassName={`anim-dialog-in max-h-[calc(100dvh-2rem)] w-full min-w-0 ${maxWidthClassName} overflow-y-auto rounded-xl border border-white/10 bg-panel p-6 shadow-[0_24px_64px_rgba(0,0,0,0.6)]`}
    >
      {children}
    </Overlay>
  );
}
