import { useState, type ReactElement, type ReactNode } from "react";
import * as Tooltip from "@radix-ui/react-tooltip";
import {
  Database,
  LayoutDashboard,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  RotateCcw,
  SlidersHorizontal,
  Users,
  type LucideIcon,
} from "lucide-react";
import { NavLink } from "react-router-dom";

import { useAuth } from "../../lib/auth";
import { useData } from "../../lib/data";

const SIDEBAR_KEY = "pgmanager.sidebar.collapsed";

function navClass(collapsed: boolean) {
  return ({ isActive }: { isActive: boolean }): string =>
    `relative flex items-center rounded-lg text-[13.5px] font-medium whitespace-nowrap transition focus-visible:outline-2 focus-visible:outline-accent ${
      collapsed
        ? "px-3 py-2 lg:h-10 lg:justify-center lg:px-0"
        : "gap-2.5 px-3 py-2"
    } ${
      isActive
        ? "bg-white/[0.07] text-zinc-50"
        : "text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-100"
    }`;
}

function iconBtnClass(collapsed: boolean): string {
  return `inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-zinc-500 transition hover:bg-white/[0.06] hover:text-zinc-100 focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-40 ${
    collapsed ? "lg:mx-auto" : ""
  }`;
}

function CountBadge({
  count,
  hiddenOnDesktop,
}: {
  count: number;
  hiddenOnDesktop: boolean;
}) {
  return (
    <span
      className={`ml-auto rounded-md bg-white/[0.06] px-1.5 py-0.5 text-[11px] leading-none font-medium text-zinc-400 tabular-nums ${
        hiddenOnDesktop ? "lg:hidden" : ""
      }`}
    >
      {count}
    </span>
  );
}

function SidebarTooltip({
  label,
  count,
  children,
}: {
  label: string;
  count: number | null;
  children: ReactElement;
}) {
  return (
    <Tooltip.Root>
      <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content
          side="right"
          sideOffset={8}
          collisionPadding={8}
          className="z-50 flex items-center gap-1.5 rounded-md border border-white/10 bg-raised px-2.5 py-1.5 text-[13px] text-zinc-100 shadow-xl"
        >
          {label}
          {count !== null && (
            <span className="text-zinc-500 tabular-nums">{count}</span>
          )}
          <Tooltip.Arrow className="fill-raised" />
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

function SidebarLink({
  to,
  end,
  icon: Icon,
  label,
  count,
  collapsed,
}: {
  to: string;
  end?: boolean;
  icon: LucideIcon;
  label: string;
  count: number | null;
  collapsed: boolean;
}) {
  const link = (
    <NavLink
      to={to}
      end={end ?? false}
      className={navClass(collapsed)}
      aria-label={collapsed ? label : undefined}
    >
      <Icon size={16} aria-hidden="true" className="shrink-0" />
      <span className={`min-w-0 flex-1 truncate ${collapsed ? "lg:sr-only" : ""}`}>
        {label}
      </span>
      {count !== null && (
        <CountBadge count={count} hiddenOnDesktop={collapsed} />
      )}
    </NavLink>
  );
  if (!collapsed) return link;
  return (
    <SidebarTooltip label={label} count={count}>
      {link}
    </SidebarTooltip>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  const { databases, users } = useData();
  const { logout } = useAuth();
  const [loggingOut, setLoggingOut] = useState(false);
  const [collapsed, setCollapsed] = useState(
    () => window.localStorage.getItem(SIDEBAR_KEY) === "true",
  );

  function toggleSidebar() {
    setCollapsed((current) => {
      const next = !current;
      window.localStorage.setItem(SIDEBAR_KEY, String(next));
      return next;
    });
  }

  const collapseButton = (
    <button
      type="button"
      aria-label="Collapse sidebar"
      onClick={toggleSidebar}
      className={iconBtnClass(false)}
    >
      <PanelLeftClose size={16} aria-hidden="true" />
    </button>
  );

  const expandButton = (
    <button
      type="button"
      aria-label="Expand sidebar"
      onClick={toggleSidebar}
      className={iconBtnClass(true)}
    >
      <PanelLeftOpen size={16} aria-hidden="true" />
    </button>
  );

  const logoutButton = (
    <button
      type="button"
      disabled={loggingOut}
      onClick={() => {
        setLoggingOut(true);
        void logout().finally(() => setLoggingOut(false));
      }}
      className={`flex w-full items-center rounded-lg py-2 text-[13.5px] font-medium text-zinc-400 transition hover:bg-white/[0.04] hover:text-zinc-100 focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-40 ${
        collapsed ? "justify-center px-0" : "gap-2.5 px-3"
      }`}
    >
      <LogOut size={16} aria-hidden="true" className="shrink-0" />
      <span className={`min-w-0 flex-1 text-left ${collapsed ? "lg:sr-only" : ""}`}>
        Log out
      </span>
    </button>
  );

  return (
    <Tooltip.Provider delayDuration={200}>
      <div className="app-shell" data-collapsed={collapsed ? "true" : "false"}>
        <aside className="border-b border-white/[0.06] bg-panel/70 lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col lg:border-r lg:border-b-0">
          <div
            className={`flex items-center pb-2 pt-4 ${
              collapsed
                ? "px-4 lg:justify-center lg:px-2 lg:pt-5"
                : "justify-between px-4 lg:px-5"
            }`}
          >
            <img
              src="/logo.png"
              alt="pgmanager"
              width={44}
              height={44}
              className={`h-11 w-11 object-contain ${
                collapsed ? "lg:h-8 lg:w-8" : ""
              }`}
            />
            {!collapsed && (
              <span className="hidden lg:inline-flex">
                <SidebarTooltip label="Collapse sidebar" count={null}>
                  {collapseButton}
                </SidebarTooltip>
              </span>
            )}
          </div>

          {collapsed && (
            <div className="hidden justify-center pb-2 lg:flex">
              <SidebarTooltip label="Expand sidebar" count={null}>
                {expandButton}
              </SidebarTooltip>
            </div>
          )}

          <nav
            aria-label="Main"
            className={`flex gap-1 overflow-x-auto px-3 py-2 lg:mt-4 lg:flex-col lg:overflow-visible ${
              collapsed ? "lg:px-2" : "lg:px-3"
            }`}
          >
            <SidebarLink
              to="/"
              end
              icon={LayoutDashboard}
              label="Overview"
              count={null}
              collapsed={collapsed}
            />
            <SidebarLink
              to="/databases"
              icon={Database}
              label="Databases"
              count={databases?.length ?? null}
              collapsed={collapsed}
            />
            <SidebarLink
              to="/restore"
              icon={RotateCcw}
              label="Restore"
              count={null}
              collapsed={collapsed}
            />
            <SidebarLink
              to="/pgbouncer"
              icon={SlidersHorizontal}
              label="PgBouncer"
              count={null}
              collapsed={collapsed}
            />
            <SidebarLink
              to="/users"
              icon={Users}
              label="Accounts"
              count={users?.length ?? null}
              collapsed={collapsed}
            />
          </nav>

          <div
            className={`px-3 pt-1 pb-3 lg:mt-auto lg:pt-6 lg:pb-4 ${
              collapsed ? "lg:px-2" : ""
            }`}
          >
            {collapsed ? (
              <SidebarTooltip label="Log out" count={null}>
                {logoutButton}
              </SidebarTooltip>
            ) : (
              logoutButton
            )}
          </div>
        </aside>

        <main className="min-w-0">
          <div className="mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-8 lg:py-8">
            {children}
          </div>
        </main>
      </div>
    </Tooltip.Provider>
  );
}
