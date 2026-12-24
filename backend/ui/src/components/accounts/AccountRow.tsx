import { Copy, KeyRound, ShieldCheck, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { messageOf } from "../../lib/errors";
import type { ManagedUser } from "../../api/generated.schemas";
import { copyText } from "../../lib/clipboard";
import {
  buildConnectionString,
  connectionEndpoints,
} from "../../lib/connection";
import { useData } from "../../lib/data";
import { btnGhost, iconBtn, iconBtnDanger } from "../../lib/ui";
import ConfirmDialog from "../ui/ConfirmDialog";
import { useToast } from "../ui/Toast";

const ACCOUNT_TYPE_LABELS = {
  full: "Full access",
  app: "App access",
  readonly: "Read-only",
} as const;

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
  const { users, setFullAccess } = useData();
  const [confirmingFull, setConfirmingFull] = useState(false);
  const [converting, setConverting] = useState(false);
  const database = encodeURIComponent(user.database);
  const hasFullAccount = (users ?? []).some(
    (item) => item.database === user.database && item.account_type === "full",
  );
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

  async function confirmSetFull() {
    if (converting) return;
    setConverting(true);
    try {
      await setFullAccess(user.username);
      toast.success(`Account ${user.username} now has full access.`);
      setConfirmingFull(false);
    } catch (cause) {
      toast.error(messageOf(cause));
    } finally {
      setConverting(false);
    }
  }

  return (
    <>
      <div className="flex items-center gap-3.5 px-6 py-4 transition hover:bg-white/[0.02]">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white/[0.06] text-[15px] font-semibold text-zinc-200">
          {user.username.charAt(0).toUpperCase()}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <p className="truncate font-mono text-[16px] font-medium text-zinc-100">
              {user.username}
            </p>
            <span className="shrink-0 rounded-md bg-white/[0.06] px-1.5 py-0.5 text-[12px] leading-none font-medium text-zinc-400">
              {ACCOUNT_TYPE_LABELS[user.account_type]}
            </span>
          </div>
          {showDatabase && (
            <Link
              to={`/databases/${database}`}
              className="mt-0.5 block truncate font-mono text-[14px] text-zinc-500 transition hover:text-accent focus-visible:outline-2 focus-visible:outline-accent"
            >
              {user.database}
            </Link>
          )}
        </div>
        {user.account_type !== "full" && !hasFullAccount && (
          <button
            type="button"
            className={btnGhost}
            aria-label={`Make ${user.username} full access`}
            onClick={() => setConfirmingFull(true)}
          >
            <ShieldCheck size={14} aria-hidden="true" />
            <span className="hidden sm:inline">Make full access</span>
          </button>
        )}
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

      {confirmingFull && (
        <ConfirmDialog
          title="Make full access?"
          description={
            <>
              <code className="font-mono text-zinc-200">{user.username}</code>{" "}
              will become the owner of{" "}
              <code className="font-mono text-zinc-200">{user.database}</code>,
              its tables and other objects. Ownership of existing objects moves
              to this account, and it can then create, alter and drop tables.
            </>
          }
          confirmLabel="Make full access"
          busy={converting}
          onCancel={() => setConfirmingFull(false)}
          onConfirm={() => void confirmSetFull()}
        />
      )}
    </>
  );
}
