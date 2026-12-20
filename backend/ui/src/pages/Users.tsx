import { useMemo, useState } from "react";
import { ChevronDown, Plus, Search, Trash2, Users } from "lucide-react";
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
import { btnPrimary, cardClass, iconBtnDanger, inputClass, selectClass } from "../lib/ui";
import { useCreateDrawer } from "../lib/useCreateDrawer";

const ALL_DATABASES = "";

export default function UsersPage() {
  const { databases, users, loading, error, refresh, deleteUser } = useData();
  const toast = useToast();
  const drawer = useCreateDrawer();
  const [params] = useSearchParams();
  const [query, setQuery] = useState("");
  const [databaseFilter, setDatabaseFilter] = useState<string>(
    () => params.get("database") ?? ALL_DATABASES,
  );
  const [pendingDelete, setPendingDelete] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (users ?? []).filter(
      (user) =>
        (needle === "" || user.username.toLowerCase().includes(needle)) &&
        (databaseFilter === ALL_DATABASES || user.database === databaseFilter),
    );
  }, [users, query, databaseFilter]);

  async function confirmDelete() {
    if (pendingDelete === null || busy) return;
    const username = pendingDelete;
    setBusy(true);
    try {
      await deleteUser(username);
      toast.success(`User ${username} deleted.`);
      setPendingDelete(null);
    } catch (cause) {
      toast.error(messageOf(cause));
    } finally {
      setBusy(false);
    }
  }

  function clearFilters() {
    setQuery("");
    setDatabaseFilter(ALL_DATABASES);
  }

  return (
    <>
      <PageHeader
        title="Users"
        description="PostgreSQL logins that applications use to connect through PgBouncer."
        actions={
          <button
            type="button"
            className={btnPrimary}
            onClick={() =>
              drawer.open(
                "user",
                databaseFilter === ALL_DATABASES ? undefined : databaseFilter,
              )
            }
          >
            <Plus size={15} aria-hidden="true" />
            New user
          </button>
        }
      />

      {error !== null && users === null && !loading && (
        <ErrorState message={error} onRetry={refresh} />
      )}

      {loading && users === null && <SkeletonRows rows={3} />}

      {users !== null && users.length === 0 && (
        <EmptyState
          icon={Users}
          title="No users yet"
          description="Create a user to give an application credentials for one database."
          actionLabel="New user"
          onAction={() => drawer.open("user")}
        />
      )}

      {users !== null && users.length > 0 && (
        <>
          <div className="mb-4 flex flex-col gap-2 sm:flex-row">
            <div className="relative max-w-sm flex-1">
              <Search
                size={15}
                aria-hidden="true"
                className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-zinc-500"
              />
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                aria-label="Search users"
                className={`${inputClass} pl-9`}
              />
            </div>
            <div className="relative sm:w-56">
              <select
                value={databaseFilter}
                onChange={(event) => setDatabaseFilter(event.target.value)}
                aria-label="Filter by database"
                className={`${selectClass} font-mono`}
              >
                <option value={ALL_DATABASES}>All databases</option>
                {(databases ?? []).map((database) => (
                  <option key={database.name} value={database.name}>
                    {database.name}
                  </option>
                ))}
              </select>
              <ChevronDown
                size={15}
                aria-hidden="true"
                className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-zinc-500"
              />
            </div>
          </div>

          {filtered.length === 0 ? (
            <EmptyState
              icon={Search}
              title="No users match your filters"
              description="No user matches the current search and database filter."
              actionLabel="Clear filters"
              onAction={clearFilters}
            />
          ) : (
            <div className={`${cardClass} divide-y divide-white/[0.06] overflow-hidden`}>
              {filtered.map((user) => (
                <div
                  key={user.username}
                  className="flex items-center gap-3.5 px-5 py-4 transition hover:bg-white/[0.02]"
                >
                  <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white/[0.06] text-[13px] font-semibold text-zinc-200">
                    {user.username.charAt(0).toUpperCase()}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-mono text-[14px] font-medium text-zinc-100">
                      {user.username}
                    </p>
                    <p className="mt-0.5 truncate font-mono text-xs text-zinc-500">
                      {user.database}
                    </p>
                  </div>
                  <button
                    type="button"
                    className={iconBtnDanger}
                    aria-label={`Delete user ${user.username}`}
                    onClick={() => setPendingDelete(user.username)}
                  >
                    <Trash2 size={15} aria-hidden="true" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {pendingDelete !== null && (
        <ConfirmDialog
          title="Delete user?"
          description={
            <>
              The login{" "}
              <code className="font-mono text-zinc-200">{pendingDelete}</code> will
              be removed. Applications using it will lose access immediately.
            </>
          }
          confirmLabel="Delete user"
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
