import { useMemo, useState } from "react";
import { ChevronDown, Plus, Search } from "lucide-react";
import { useSearchParams } from "react-router-dom";

import type { ManagedUser } from "../api/generated.schemas";
import { messageOf } from "../lib/errors";
import AccountRow from "../components/accounts/AccountRow";
import ConfirmDialog from "../components/ui/ConfirmDialog";
import CreateDrawer from "../components/creation/CreateDrawer";
import EmptyState from "../components/ui/EmptyState";
import ErrorState from "../components/ui/ErrorState";
import PageHeader from "../components/ui/PageHeader";
import ResetPasswordDrawer from "../components/accounts/ResetPasswordDrawer";
import { SkeletonRows } from "../components/ui/Skeleton";
import { useToast } from "../components/ui/Toast";
import { useData } from "../lib/data";
import { btnPrimary, cardClass, inputClass, selectClass } from "../lib/ui";
import { useCreateDrawer } from "../hooks/useCreateDrawer";

import InlineCode from "../components/ui/InlineCode";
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
  const [pendingDelete, setPendingDelete] = useState<ManagedUser | null>(null);
  const [resetAccount, setResetAccount] = useState<ManagedUser | null>(null);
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
    const username = pendingDelete.username;
    setBusy(true);
    try {
      await deleteUser(username);
      toast.success(`Account ${username} deleted.`);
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
        title="Accounts"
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
            New account
          </button>
        }
      />

      {error !== null && users === null && !loading && (
        <ErrorState message={error} onRetry={() => void refresh()} />
      )}

      {loading && users === null && <SkeletonRows rows={3} />}

      {users !== null && users.length === 0 && (
        <EmptyState
          icon={Search}
          title="No accounts yet"
          actionLabel="New account"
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
                aria-label="Search accounts"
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
              title="No accounts match your filters"
              actionLabel="Clear filters"
              onAction={clearFilters}
            />
          ) : (
            <div className={`${cardClass} divide-y divide-white/[0.06] overflow-hidden`}>
              {filtered.map((user) => (
                <AccountRow
                  key={user.username}
                  user={user}
                  showDatabase
                  onReset={setResetAccount}
                  onDelete={setPendingDelete}
                />
              ))}
            </div>
          )}
        </>
      )}

      {pendingDelete !== null && (
        <ConfirmDialog
          title="Delete account?"
          description={
            <>
              The login{" "}
              <InlineCode>
                {pendingDelete.username}
              </InlineCode>{" "}
              will be removed. Applications using it will lose access
              immediately.
              {pendingDelete.account_type === "full" && (
                <>
                  {" "}This is the full-access account: ownership of{" "}
                  <InlineCode>
                    {pendingDelete.database}
                  </InlineCode>{" "}
                  and its tables returns to pgmanager, and the account loses the
                  ability to create or change tables.
                </>
              )}
            </>
          }
          confirmLabel="Delete account"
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
      />

      <ResetPasswordDrawer
        account={resetAccount}
        onClose={() => setResetAccount(null)}
      />
    </>
  );
}
