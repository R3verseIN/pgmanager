import { Copy, KeyRound, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";

import { messageOf, type ManagedUser } from "../api";
import { copyText } from "../lib/clipboard";
import {
  buildConnectionString,
  connectionEndpoints,
} from "../lib/connection";
import { btnGhost, iconBtn, iconBtnDanger } from "../lib/ui";
import { useToast } from "./Toast";

interface AccountRowProps {
  user: ManagedUser;
  showDatabase?: boolean;
  onReset: (user: ManagedUser) => void;
  onDelete: (user: ManagedUser) => void;
}

export default function AccountRow({
  user,
  showDatabase = false,
  onReset,
  onDelete,
}: AccountRowProps) {
  const toast = useToast();
  const database = encodeURIComponent(user.database);
  const endpoints = connectionEndpoints();
  const primary = endpoints[0];
  if (primary === undefined) {
    throw new Error("No access path is enabled in .env");
  }
  const connectionString = buildConnectionString(
    { database: user.database, username: user.username },
    primary,
  );

  async function copyConnectionString() {
    try {
      await copyText(connectionString);
      toast.success(`Connection string for ${user.username} copied.`);
    } catch (cause) {
      toast.error(`Could not copy connection string: ${messageOf(cause)}`);
    }
  }

  return (
    <div className="flex items-center gap-3.5 px-6 py-4 transition hover:bg-white/[0.02]">
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white/[0.06] text-[15px] font-semibold text-zinc-200">
        {user.username.charAt(0).toUpperCase()}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate font-mono text-[16px] font-medium text-zinc-100">
          {user.username}
        </p>
        {showDatabase && (
          <Link
            to={`/databases/${database}`}
            className="mt-0.5 block truncate font-mono text-[14px] text-zinc-500 transition hover:text-accent focus-visible:outline-2 focus-visible:outline-accent"
          >
            {user.database}
          </Link>
        )}
      </div>
      <button
        type="button"
        className={iconBtn}
        aria-label={`Copy connection string for ${user.username}`}
        title="Copy connection string (no password)"
        onClick={() => void copyConnectionString()}
      >
        <Copy size={15} aria-hidden="true" />
      </button>
      <button
        type="button"
        className={btnGhost}
        aria-label={`Reset password for ${user.username}`}
        onClick={() => onReset(user)}
      >
        <KeyRound size={14} aria-hidden="true" />
        <span className="hidden sm:inline">Reset password</span>
      </button>
      <button
        type="button"
        className={iconBtnDanger}
        aria-label={`Delete account ${user.username}`}
        onClick={() => onDelete(user)}
      >
        <Trash2 size={15} aria-hidden="true" />
      </button>
    </div>
  );
}
