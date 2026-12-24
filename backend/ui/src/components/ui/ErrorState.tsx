import { CircleAlert, RefreshCw } from "lucide-react";

import { btnSecondary, cardClass } from "../../lib/ui";

interface ErrorStateProps {
  message: string;
  onRetry: () => void;
}

export default function ErrorState({ message, onRetry }: ErrorStateProps) {
  return (
    <div
      role="alert"
      className={`${cardClass} flex flex-col items-start gap-3 px-6 py-4 sm:flex-row sm:items-center`}
    >
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-red-400/10 text-red-400">
        <CircleAlert size={17} aria-hidden="true" />
      </span>
      <p className="min-w-0 flex-1 text-[15px] leading-relaxed text-zinc-300">
        {message}
      </p>
      <button type="button" className={btnSecondary} onClick={() => void onRetry()}>
        <RefreshCw size={14} aria-hidden="true" />
        Retry
      </button>
    </div>
  );
}
