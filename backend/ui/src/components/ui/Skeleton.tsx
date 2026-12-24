import { cardClass } from "../../lib/ui";

export function SkeletonRows({ rows = 3 }: { rows?: number }) {
  return (
    <div className={`${cardClass} divide-y divide-white/[0.06] overflow-hidden`}>
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className="flex items-center gap-3.5 px-6 py-4">
          <div className="h-9 w-9 shrink-0 animate-pulse rounded-lg bg-white/[0.06]" />
          <div className="min-w-0 flex-1">
            <div className="h-3.5 w-40 max-w-full animate-pulse rounded bg-white/[0.07]" />
            <div className="mt-2 h-3 w-24 animate-pulse rounded bg-white/[0.05]" />
          </div>
          <div className="h-8 w-8 animate-pulse rounded-lg bg-white/[0.05]" />
        </div>
      ))}
    </div>
  );
}

export function SkeletonStats() {
  return (
    <div className="grid grid-cols-1 items-stretch gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {Array.from({ length: 4 }, (_, index) => (
        <div key={index} className={`${cardClass} flex h-full flex-col px-6 py-5`}>
          <div className="h-[18px] w-28 animate-pulse rounded bg-white/[0.06]" />
          <div className="mt-2 h-8 w-14 animate-pulse rounded bg-white/[0.07]" />
        </div>
      ))}
    </div>
  );
}
