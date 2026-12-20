import type { ReactNode } from "react";
import { Database, Users } from "lucide-react";
import { NavLink } from "react-router-dom";

export default function Shell({ children }: { children: ReactNode }) {
  const linkClass = ({ isActive }: { isActive: boolean }) =>
    isActive ? "nav-item active" : "nav-item";

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">
            <Database size={14} strokeWidth={1.75} />
          </span>
          pgmanager
        </div>
        <nav className="nav" aria-label="Main">
          <div className="nav-label">Manage</div>
          <NavLink to="/databases" className={linkClass}>
            <Database size={16} strokeWidth={1.75} />
            Databases
          </NavLink>
          <NavLink to="/users" className={linkClass}>
            <Users size={16} strokeWidth={1.75} />
            Users
          </NavLink>
        </nav>
      </aside>
      <main className="main">{children}</main>
    </div>
  );
}
