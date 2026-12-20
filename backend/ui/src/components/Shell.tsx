import type { ReactNode } from "react";
import { Database, LayoutDashboard, Users } from "lucide-react";
import { NavLink } from "react-router-dom";

import { useData } from "../lib/data";

function navClass({ isActive }: { isActive: boolean }): string {
  return `flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13px] font-medium whitespace-nowrap transition focus-visible:outline-2 focus-visible:outline-accent ${
    isActive
      ? "bg-white/[0.07] text-zinc-50"
      : "text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-100"
  }`;
}

function CountBadge({ count }: { count: number | null }) {
  if (count === null) return null;
  return (
    <span className="ml-auto rounded-md bg-white/[0.06] px-1.5 py-0.5 text-[11px] leading-none font-medium text-zinc-400 tabular-nums">
      {count}
    </span>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  const { databases, users } = useData();

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[240px_minmax(0,1fr)]">
      <aside className="border-b border-white/[0.06] bg-panel/70 lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:border-r lg:border-b-0">
        <div className="flex items-center gap-2.5 px-4 pt-4 pb-2 lg:px-5 lg:pt-5">
          <img
            src="/logo.png"
            alt=""
            width={28}
            height={28}
            className="h-7 w-7 rounded-md object-contain"
          />
          <span className="text-[15px] font-semibold tracking-tight text-zinc-50">
            pgmanager
          </span>
        </div>

        <nav
          aria-label="Main"
          className="flex gap-1 overflow-x-auto px-3 py-2 lg:mt-4 lg:flex-col lg:overflow-visible lg:px-3"
        >
          <NavLink to="/" end className={navClass}>
            <LayoutDashboard size={16} aria-hidden="true" className="shrink-0" />
            Overview
          </NavLink>
          <NavLink to="/databases" className={navClass}>
            <Database size={16} aria-hidden="true" className="shrink-0" />
            Databases
            <CountBadge count={databases?.length ?? null} />
          </NavLink>
          <NavLink to="/users" className={navClass}>
            <Users size={16} aria-hidden="true" className="shrink-0" />
            Users
            <CountBadge count={users?.length ?? null} />
          </NavLink>
        </nav>

        <p className="mt-auto hidden px-5 pt-6 pb-5 text-xs leading-relaxed text-zinc-500 lg:block">
          Applications connect through PgBouncer on port 5432.
        </p>
      </aside>

      <main className="min-w-0">
        <div className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-8 lg:py-10">
          {children}
        </div>
      </main>
    </div>
  );
}
