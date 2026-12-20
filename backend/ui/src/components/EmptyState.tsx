import type { LucideIcon } from "lucide-react";

import { btnPrimary, btnSecondary } from "../lib/ui";

interface EmptyStateProps {
  icon: LucideIcon;
  title: string;
  description: string;
  actionLabel: string;
  onAction: () => void;
  secondaryActionLabel?: string;
  onSecondaryAction?: () => void;
}

export default function EmptyState({
  icon: Icon,
  title,
  description,
  actionLabel,
  onAction,
  secondaryActionLabel,
  onSecondaryAction,
}: EmptyStateProps) {
  return (
    <div className="rounded-xl border border-dashed border-white/10 bg-white/[0.015] px-6 py-14 text-center">
      <span className="mx-auto grid h-11 w-11 place-items-center rounded-xl bg-white/[0.05] text-zinc-400">
        <Icon size={20} aria-hidden="true" />
      </span>
      <h2 className="mt-4 text-[15px] font-semibold tracking-tight text-zinc-100">
        {title}
      </h2>
      <p className="mx-auto mt-1.5 max-w-sm text-[13px] leading-relaxed text-zinc-400">
        {description}
      </p>
      <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
        <button type="button" className={btnPrimary} onClick={onAction}>
          {actionLabel}
        </button>
        {secondaryActionLabel !== undefined && onSecondaryAction !== undefined && (
          <button
            type="button"
            className={btnSecondary}
            onClick={onSecondaryAction}
          >
            {secondaryActionLabel}
          </button>
        )}
      </div>
    </div>
  );
}
