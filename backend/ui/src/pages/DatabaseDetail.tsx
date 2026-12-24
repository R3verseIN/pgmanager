import { useMemo, useState } from "react";
import {
  ArrowLeft,
  Copy,
  Database,
  DatabaseBackup,
  Plus,
  Settings2,
  Table2,
  Trash2,
  Users,
} from "lucide-react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { messageOf } from "../lib/errors";
import AccountRow from "../components/accounts/AccountRow";
import BackupSection from "../components/backup/BackupSection";
import ConfirmDialog from "../components/ui/ConfirmDialog";
import CreateDrawer from "../components/creation/CreateDrawer";
import EmptyState from "../components/ui/EmptyState";
import ErrorState from "../components/ui/ErrorState";
import ResetPasswordDrawer from "../components/accounts/ResetPasswordDrawer";
import { SkeletonRows } from "../components/ui/Skeleton";
import TableBrowser from "../components/tables/TableBrowser";
import Tabs, { type TabItem } from "../components/ui/Tabs";
import { useToast } from "../components/ui/Toast";
import { copyText } from "../lib/clipboard";
import {
  connectionEndpoints,
  buildConnectionTemplate,
  type ConnectionEndpoint,
} from "../lib/connection";
import { useData } from "../lib/data";
import { accountCountLabel } from "../lib/text";
import { btnGhost, btnPrimary, cardClass, btnDangerOutline } from "../lib/ui";
import { useCreateDrawer } from "../hooks/useCreateDrawer";
import type { ManagedUser } from "../api/generated.schemas";

const TAB_IDS = ["connection", "accounts", "data", "backup", "danger"] as const;
type TabId = (typeof TAB_IDS)[number];

function isTabId(value: string | null): value is TabId {
  return value !== null && (TAB_IDS as readonly string[]).includes(value);
}

export default function DatabaseDetail() {
  const { name = "" } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const toast = useToast();
  const drawer = useCreateDrawer();
  const { databases, users, loading, error, refresh, deleteDatabase, deleteUser } =
    useData();
  const [pendingDelete, setPendingDelete] = useState<ManagedUser | null>(null);
  const [pendingDbDelete, setPendingDbDelete] = useState(false);
  const [resetAccount, setResetAccount] = useState<ManagedUser | null>(null);
  const [busy, setBusy] = useState(false);

  const databaseAccounts = useMemo(
    () => (users ?? []).filter((user) => user.database === name),
    [users, name],
  );

  const exists = databases?.some((database) => database.name === name) ?? false;
  const endpoints = connectionEndpoints();

  const tabParam = params.get("tab");
  const activeTab: TabId = isTabId(tabParam) ? tabParam : "connection";

  function selectTab(next: TabId) {
    const nextParams = new URLSearchParams(params);
    if (next === "connection") {
      nextParams.delete("tab");
    } else {
      nextParams.set("tab", next);
    }
    setParams(nextParams, { replace: true });
  }

  const tabs: TabItem<TabId>[] = [
    {
      id: "connection",
      label: "Connection",
      icon: <Settings2 size={15} aria-hidden="true" />,
    },
    {
      id: "accounts",
      label: "Accounts",
      icon: <Users size={15} aria-hidden="true" />,
      badge: (
        <span className="rounded-md bg-white/[0.06] px-1.5 py-0.5 text-[12px] leading-none font-medium text-zinc-400 tabular-nums">
          {databaseAccounts.length}
        </span>
      ),
    },
    {
      id: "data",
      label: "Data",
      icon: <Table2 size={15} aria-hidden="true" />,
    },
    {
      id: "backup",
      label: "Backup",
      icon: <DatabaseBackup size={15} aria-hidden="true" />,
    },
    {
      id: "danger",
      label: "Danger zone",
      icon: <Trash2 size={15} aria-hidden="true" />,
    },
  ];

  async function copy(value: string, label: string) {
    try {
      await copyText(value);
      toast.success(`${label} copied.`);
    } catch (cause) {
      toast.error(`Could not copy ${label.toLowerCase()}: ${messageOf(cause)}`);
    }
  }

  async function confirmDeleteUser() {
    if (pendingDelete === null || busy) return;
    setBusy(true);
    try {
      await deleteUser(pendingDelete.username);
      toast.success(`Account ${pendingDelete.username} deleted.`);
      setPendingDelete(null);
    } catch (cause) {
      toast.error(messageOf(cause));
    } finally {
      setBusy(false);
    }
  }

  async function confirmDeleteDatabase() {
    if (busy) return;
    setBusy(true);
    try {
      await deleteDatabase(name);
      toast.success(`Database ${name} deleted.`);
      navigate("/databases", { replace: true });
    } catch (cause) {
      toast.error(messageOf(cause));
      setBusy(false);
    }
  }

  if (loading && databases === null) {
    return <SkeletonRows rows={3} />;
  }

  if (databases !== null && !exists) {
    return (
      <div>
        <Link to="/databases" className={`${btnGhost} mb-6`}>
          <ArrowLeft size={15} aria-hidden="true" />
          Back to databases
        </Link>
        <ErrorState
          message={`Database ${name} was not found. It may have been deleted.`}
          onRetry={() => void refresh()}
        />
      </div>
    );
  }

  if (error !== null && databases === null) {
    return <ErrorState message={error} onRetry={() => void refresh()} />;
  }

  return (
    <>
      <div className="mb-6">
        <Link to="/databases" className={`${btnGhost} mb-4`}>
          <ArrowLeft size={15} aria-hidden="true" />
          Back to databases
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="grid h-11 w-11 shrink-0 place-items-center rounded-lg bg-accent/10 text-accent">
              <Database size={20} aria-hidden="true" />
            </span>
            <div>
              <h1 className="font-mono text-[22px] leading-tight font-semibold tracking-tight text-zinc-50">
                {name}
              </h1>
              <p className="mt-0.5 text-[14px] text-zinc-500">
                {accountCountLabel(databaseAccounts.length)}
              </p>
            </div>
          </div>
          <button
            type="button"
            className={btnPrimary}
            onClick={() => drawer.open("user", name)}
          >
            <Plus size={15} aria-hidden="true" />
            New account
          </button>
        </div>
      </div>

      <Tabs label="Database" tabs={tabs} active={activeTab} onChange={selectTab}>
        {activeTab === "connection" && (
          <section className={`${cardClass} overflow-hidden`}>
            <div className="flex items-center justify-between border-b border-white/[0.06] px-6 py-4">
              <h2 className="flex items-center gap-2 text-[18px] font-semibold tracking-tight text-zinc-50">
                <Settings2 size={15} aria-hidden="true" />
                Connection
              </h2>
            </div>
            <div className="divide-y divide-white/[0.06]">
              {endpoints.map((endpoint: ConnectionEndpoint) => (
                <div key={endpoint.label} className="px-6 py-4">
                  <div className="mb-2 flex items-center justify-between gap-3">
                    <span className="text-[14px] font-medium text-zinc-300">
                      {endpoint.label}
                    </span>
                    <button
                      type="button"
                      className={btnGhost}
                      onClick={() =>
                        void copy(
                          buildConnectionTemplate(name, endpoint),
                          `${endpoint.label} template`
                        )
                      }
                    >
                      <Copy size={13} aria-hidden="true" />
                      <span className="hidden sm:inline">Copy template</span>
                    </button>
                  </div>
                  <div className="flex items-center gap-2 font-mono text-[14px] text-zinc-200">
                    <span className="break-all">{endpoint.authority}</span>
                    <button
                      type="button"
                      className="shrink-0 text-zinc-500 transition hover:text-zinc-100"
                      aria-label={`Copy ${endpoint.label} host and port`}
                      onClick={() => void copy(endpoint.authority, "Host and port")}
                    >
                      <Copy size={13} aria-hidden="true" />
                    </button>
                  </div>
                  {endpoint.note && (
                    <p className="mt-1 text-[13px] leading-relaxed text-zinc-500">
                      {endpoint.note}
                    </p>
                  )}
                </div>
              ))}
              <div className="flex items-center gap-3 px-6 py-3">
                <span className="w-28 shrink-0 text-[14px] text-zinc-500">Database</span>
                <code className="min-w-0 flex-1 font-mono text-[15px] text-zinc-200">
                  {name}
                </code>
                <button
                  type="button"
                  className="text-zinc-500 transition hover:text-zinc-100"
                  aria-label="Copy database name"
                  onClick={() => void copy(name, "Database name")}
                >
                  <Copy size={14} aria-hidden="true" />
                </button>
              </div>
            </div>
            <p className="border-t border-white/[0.06] px-6 py-3 text-[14px] leading-relaxed text-zinc-500">
              A connection string is shown for every enabled access path. Passwords
              are not stored — copy the full string when you create or reset an account.
            </p>
          </section>
        )}

        {activeTab === "accounts" &&
          (databaseAccounts.length === 0 ? (
            <EmptyState
              icon={Database}
              title="No accounts for this database"
              actionLabel="New account"
              onAction={() => drawer.open("user", name)}
            />
          ) : (
            <div className={`${cardClass} divide-y divide-white/[0.06] overflow-hidden`}>
              {databaseAccounts.map((user) => (
                <AccountRow
                  key={user.username}
                  user={user}
                  onReset={setResetAccount}
                  onDelete={setPendingDelete}
                />
              ))}
            </div>
          ))}

        {activeTab === "data" && <TableBrowser key={name} database={name} />}

        {activeTab === "backup" && <BackupSection database={name} />}

        {activeTab === "danger" && (
          <section className="rounded-xl border border-red-400/20 bg-red-400/[0.03] px-6 py-5">
            <h2 className="text-[18px] font-semibold text-red-300">Danger zone</h2>
            <div className="mt-3 flex flex-wrap items-center gap-4">
              <p className="min-w-0 flex-1 text-[15px] leading-relaxed text-zinc-400">
                Deleting this database permanently removes all its tables and its{" "}
                {accountCountLabel(databaseAccounts.length).toLowerCase()}. Accounts
                lose access immediately.
              </p>
              <button
                type="button"
                className={btnDangerOutline}
                aria-label={`Delete database ${name}`}
                onClick={() => setPendingDbDelete(true)}
              >
                <Trash2 size={15} aria-hidden="true" />
                Delete database
              </button>
            </div>
          </section>
        )}
      </Tabs>

      {pendingDelete !== null && (
        <ConfirmDialog
          title="Delete account?"
          description={
            <>
              The login{" "}
              <code className="font-mono text-zinc-200">
                {pendingDelete.username}
              </code>{" "}
              will be removed. Applications using it will lose access
              immediately.
              {pendingDelete.account_type === "full" && (
                <>
                  {" "}This is the full-access account: ownership of{" "}
                  <code className="font-mono text-zinc-200">
                    {pendingDelete.database}
                  </code>{" "}
                  and its tables returns to pgmanager, and the account loses the
                  ability to create or change tables.
                </>
              )}
            </>
          }
          confirmLabel="Delete account"
          busy={busy}
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => void confirmDeleteUser()}
        />
      )}

      {pendingDbDelete && (
        <ConfirmDialog
          title="Delete database?"
          description={
            <>
              <code className="font-mono text-zinc-200">{name}</code> and all its
              data will be permanently removed, along with{" "}
              {accountCountLabel(databaseAccounts.length).toLowerCase()}. This
              cannot be undone.
            </>
          }
          confirmLabel="Delete database"
          requireText={name}
          busy={busy}
          onCancel={() => setPendingDbDelete(false)}
          onConfirm={() => void confirmDeleteDatabase()}
        />
      )}

      <CreateDrawer
        kind={drawer.kind}
        presetDatabase={drawer.presetDatabase}
        lockDatabase
        onClose={drawer.close}
        onSwitch={drawer.switchTo}
      />

      <ResetPasswordDrawer
        account={resetAccount}
        onClose={() => setResetAccount(null)}
      />
    </>
  );
}
