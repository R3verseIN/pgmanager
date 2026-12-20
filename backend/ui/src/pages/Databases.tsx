import { useMemo, useState } from "react";
import { Database, Plus, Search, Trash2, UserPlus } from "lucide-react";
import { useSearchParams } from "react-router-dom";

import { messageOf } from "../api";
import ConfirmDialog from "../components/ConfirmDialog";
import CreateDrawer from "../components/CreateDrawer";
import EmptyState from "../components/EmptyState";
import ErrorState from "../components/ErrorState";
import PageHeader from "../components/PageHeader";
import { SkeletonRows } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useData } from "../lib/data";
import { userCountLabel } from "../lib/text";
import { btnGhost, btnPrimary, cardClass, iconBtnDanger, inputClass } from "../lib/ui";
import { useCreateDrawer } from "../lib/useCreateDrawer";

export default function Databases() {
  const { databases, users, loading, error, refresh, deleteDatabase } = useData();
  const toast = useToast();
  const drawer = useCreateDrawer();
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
    return (databases ?? []).filter(
      (database) => needle === "" || database.name.toLowerCase().includes(needle),
    );
  }, [databases, query]);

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
        description="PostgreSQL databases that applications reach through PgBouncer."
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
          description="Create a database before adding a user for an application."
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
              description={`Nothing matches “${query.trim()}”.`}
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
                    className="flex items-center gap-3.5 px-5 py-4 transition hover:bg-white/[0.02]"
                  >
                    <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-accent/10 text-accent">
                      <Database size={16} aria-hidden="true" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-mono text-[14px] font-medium text-zinc-100">
                        {database.name}
                      </p>
                      <p className="mt-0.5 text-xs text-zinc-500">
                        {count === 0 ? (
                          <span className="text-amber-300/90">No users</span>
                        ) : (
                          userCountLabel(count)
                        )}
                      </p>
                    </div>
                    <button
                      type="button"
                      className={btnGhost}
                      onClick={() => drawer.open("user", database.name)}
                    >
                      <UserPlus size={14} aria-hidden="true" />
                      <span className="hidden sm:inline">New user</span>
                    </button>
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
              <code className="font-mono text-zinc-200">{pendingDelete}</code> will
              be permanently removed. This cannot be undone.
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
        onClose={drawer.close}
        onSwitch={drawer.switchTo}
      />
    </>
  );
}
