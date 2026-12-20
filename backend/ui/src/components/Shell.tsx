import { useState, type ReactNode } from "react";
import { Database, LayoutDashboard, LogOut, RotateCcw, Users } from "lucide-react";
import { NavLink } from "react-router-dom";

import { useAuth } from "../lib/auth";
import { useData } from "../lib/data";

function navClass({ isActive }: { isActive: boolean }): string {
  return `flex items-center gap-2.5 rounded-lg px-3 py-2 text-[14px] font-medium whitespace-nowrap transition focus-visible:outline-2 focus-visible:outline-accent ${
    isActive
      ? "bg-white/[0.07] text-zinc-50"
      : "text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-100"
  }`;
}

function CountBadge({ count }: { count: number | null }) {
  if (count === null) return null;
  return (
    <span className="ml-auto rounded-md bg-white/[0.06] px-1.5 py-0.5 text-[12px] leading-none font-medium text-zinc-400 tabular-nums">
      {count}
    </span>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  const { databases, users } = useData();
  const { logout } = useAuth();
  const [loggingOut, setLoggingOut] = useState(false);

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[240px_minmax(0,1fr)]">
      <aside className="border-b border-white/[0.06] bg-panel/70 lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:border-r lg:border-b-0">
        <div className="px-4 pt-4 pb-2 lg:px-6 lg:pt-5">
          <img
            src="/logo.png"
            alt="pgmanager"
            width={56}
            height={56}
            className="h-14 w-14 object-contain"
          />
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
          <NavLink to="/restore" className={navClass}>
            <RotateCcw size={16} aria-hidden="true" className="shrink-0" />
            Restore
          </NavLink>
          <NavLink to="/users" className={navClass}>
            <Users size={16} aria-hidden="true" className="shrink-0" />
            Accounts
            <CountBadge count={users?.length ?? null} />
          </NavLink>
        </nav>

        <div className="px-3 pt-1 pb-3 lg:mt-auto lg:px-3 lg:pt-6 lg:pb-4">
          <button
            type="button"
            disabled={loggingOut}
            onClick={() => {
              setLoggingOut(true);
              void logout().finally(() => setLoggingOut(false));
            }}
            className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-[14px] font-medium text-zinc-400 transition hover:bg-white/[0.04] hover:text-zinc-100 focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-40"
          >
            <LogOut size={16} aria-hidden="true" className="shrink-0" />
            Log out
          </button>
        </div>
      </aside>

      <main className="min-w-0">
        <div className="mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-8 lg:py-8">
          {children}
        </div>
      </main>
    </div>
  );
}
