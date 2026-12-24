import { useMemo, useState } from "react";
import { ChevronRight, Database, Plus, Search, Trash2, UserPlus } from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { messageOf } from "../lib/errors";
import ConfirmDialog from "../components/ui/ConfirmDialog";
import CreateDrawer from "../components/creation/CreateDrawer";
import EmptyState from "../components/ui/EmptyState";
import ErrorState from "../components/ui/ErrorState";
import PageHeader from "../components/ui/PageHeader";
import { SkeletonRows } from "../components/ui/Skeleton";
import { useToast } from "../components/ui/Toast";
import { useData } from "../lib/data";
import { accountCountLabel, connectionCountLabel, formatBytes } from "../lib/text";
import { btnGhost, btnPrimary, cardClass, iconBtnDanger, inputClass } from "../lib/ui";
import { useCreateDrawer } from "../hooks/useCreateDrawer";

import InlineCode from "../components/ui/InlineCode";
export default function Databases() {
  const { databases, users, loading, error, refresh, deleteDatabase } = useData();
  const toast = useToast();
  const drawer = useCreateDrawer();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [query, setQuery] = useState(() => params.get("q") ?? "");
  const [pendingDelete, setPendingDelete] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const userCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const user of users ?? []) {
      counts.set(user.database, (counts.get(user.database) ?? 0) + 1);
    }
    return counts;
  }, [users]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const noAccounts = params.get("noaccounts") === "1";
    return (databases ?? []).filter((database) => {
      if (needle !== "" && !database.name.toLowerCase().includes(needle)) return false;
      if (noAccounts && (userCounts.get(database.name) ?? 0) > 0) return false;
      return true;
    });
  }, [databases, query, userCounts, params]);

  async function confirmDelete() {
    if (pendingDelete === null || busy) return;
    const name = pendingDelete;
    setBusy(true);
    try {
      await deleteDatabase(name);
      toast.success(`Database ${name} deleted.`);
      setPendingDelete(null);
    } catch (cause) {
      toast.error(messageOf(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Databases"
        actions={
          <button
            type="button"
            className={btnPrimary}
            onClick={() => drawer.open("database")}
          >
            <Plus size={15} aria-hidden="true" />
            New database
          </button>
        }
      />

      {error !== null && databases === null && !loading && (
        <ErrorState message={error} onRetry={refresh} />
      )}

      {loading && databases === null && <SkeletonRows rows={3} />}

      {databases !== null && databases.length === 0 && (
        <EmptyState
          icon={Database}
          title="No databases yet"
          actionLabel="New database"
          onAction={() => drawer.open("database")}
        />
      )}

      {databases !== null && databases.length > 0 && (
        <>
          <div className="relative mb-4 max-w-sm">
            <Search
              size={15}
              aria-hidden="true"
              className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-zinc-500"
            />
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              aria-label="Search databases"
              className={`${inputClass} pl-9`}
            />
          </div>

          {filtered.length === 0 ? (
            <EmptyState
              icon={Search}
              title="No databases match your search"
              actionLabel="Clear search"
              onAction={() => setQuery("")}
            />
          ) : (
            <div className={`${cardClass} divide-y divide-white/[0.06] overflow-hidden`}>
              {filtered.map((database) => {
                const count = userCounts.get(database.name) ?? 0;
                return (
                  <div
                    key={database.name}
                    className="flex items-center gap-3.5 px-6 py-4 transition hover:bg-white/[0.02]"
                  >
                    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-accent/10 text-accent">
                      <Database size={16} aria-hidden="true" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <Link
                        to={`/databases/${encodeURIComponent(database.name)}`}
                        className="block truncate font-mono text-[16px] font-medium text-zinc-100 transition hover:text-accent focus-visible:outline-2 focus-visible:outline-accent"
                      >
                        {database.name}
                      </Link>
                      <p className="mt-0.5 text-[14px] text-zinc-500">
                        {count === 0 ? (
                          <span className="text-amber-300/90">No accounts</span>
                        ) : (
                          accountCountLabel(count)
                        )}{" "}
                        · {formatBytes(database.size_bytes)} ·{" "}
                        {connectionCountLabel(database.connections)}
                      </p>
                    </div>
                    <button
                      type="button"
                      className={btnGhost}
                      onClick={() => drawer.open("user", database.name)}
                    >
                      <UserPlus size={14} aria-hidden="true" />
                      <span className="hidden sm:inline">New account</span>
                    </button>
                    <Link
                      to={`/databases/${encodeURIComponent(database.name)}`}
                      className="text-zinc-600 transition hover:text-zinc-200"
                      aria-label={`Open ${database.name}`}
                    >
                      <ChevronRight size={16} aria-hidden="true" />
                    </Link>
                    <button
                      type="button"
                      className={iconBtnDanger}
                      aria-label={`Delete database ${database.name}`}
                      onClick={() => setPendingDelete(database.name)}
                    >
                      <Trash2 size={15} aria-hidden="true" />
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}

      {pendingDelete !== null && (
        <ConfirmDialog
          title="Delete database?"
          description={
            <>
              Every table and row in{" "}
              <InlineCode>{pendingDelete}</InlineCode>{" "}
              and all accounts assigned to it will be permanently removed. This
              cannot be undone.
            </>
          }
          confirmLabel="Delete database"
          requireText={pendingDelete}
          busy={busy}
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => void confirmDelete()}
        />
      )}

      <CreateDrawer
        kind={drawer.kind}
        presetDatabase={drawer.presetDatabase}
        lockDatabase={drawer.presetDatabase !== undefined}
        onClose={drawer.close}
        onSwitch={drawer.switchTo}
        onDatabaseCreated={(name) => {
          drawer.close();
          navigate(
            `/databases/${encodeURIComponent(name)}?create=user&database=${encodeURIComponent(name)}`,
          );
        }}
      />
    </>
  );
}
