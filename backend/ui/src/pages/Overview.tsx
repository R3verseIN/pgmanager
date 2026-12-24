import { ArrowRight, Database, Plus } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

import CreateDrawer from "../components/creation/CreateDrawer";
import HealthPanel from "../components/health/HealthPanel";
import EmptyState from "../components/ui/EmptyState";
import ErrorState from "../components/ui/ErrorState";
import PageHeader from "../components/ui/PageHeader";
import { SkeletonStats } from "../components/ui/Skeleton";
import { useData } from "../lib/data";
import {
  accountCountLabel,
  connectionCountLabel,
  formatBytes,
} from "../lib/text";
import { btnPrimary, cardClass } from "../lib/ui";
import { useCreateDrawer } from "../hooks/useCreateDrawer";

function StatCard({
  label,
  value,
  meta,
  warning,
}: {
  label: string;
  value: number;
  meta?: string;
  warning?: boolean;
}) {
  return (
    <div className={`${cardClass} flex h-full min-w-0 flex-col px-6 py-5`}>
      <div className="flex items-baseline justify-between gap-3">
        <p className="min-w-0 text-[14px] text-zinc-500">{label}</p>
        {meta !== undefined && (
          <p className="shrink-0 text-[13px] text-zinc-500">{meta}</p>
        )}
      </div>
      <p
        className={`mt-2 text-[32px] leading-none font-semibold tracking-tight tabular-nums ${
          warning === true && value > 0 ? "text-amber-300" : "text-zinc-50"
        }`}
      >
        {value}
      </p>
    </div>
  );
}

export default function Overview() {
  const { databases, users, loading, error, refresh } = useData();
  const drawer = useCreateDrawer();
  const navigate = useNavigate();

  const userCounts = new Map<string, number>();
  for (const user of users ?? []) {
    userCounts.set(user.database, (userCounts.get(user.database) ?? 0) + 1);
  }
  const databasesWithoutUsers =
    databases?.filter((database) => !userCounts.has(database.name)).length ?? 0;
  const totalSize =
    databases?.reduce((total, database) => total + database.size_bytes, 0) ?? 0;
  const totalConnections =
    databases?.reduce((total, database) => total + database.connections, 0) ?? 0;

  const previewDatabases = databases?.slice(0, 6) ?? [];
  const previewUsers = users?.slice(0, 6) ?? [];

  const isEmpty =
    databases !== null && users !== null && databases.length === 0 && users.length === 0;

  return (
    <>
      <PageHeader
        title="Overview"
        actions={
          <>
            <button
              type="button"
              className={btnPrimary}
              onClick={() => drawer.open("database")}
            >
              <Plus size={15} aria-hidden="true" />
              New database
            </button>
            <button
              type="button"
              className={btnPrimary}
              onClick={() => drawer.open("user")}
            >
              <Plus size={15} aria-hidden="true" />
              New account
            </button>
          </>
        }
      />

      <div className="mb-6">
        <HealthPanel />
      </div>

      {loading && databases === null && <SkeletonStats />}

      {error !== null && databases === null && !loading && (
        <ErrorState message={error} onRetry={refresh} />
      )}

      {databases !== null && users !== null && !isEmpty && (
        <div className="flex flex-col gap-6">
          <div className="grid grid-cols-1 items-stretch gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              label="Databases"
              value={databases.length}
              meta={`${formatBytes(totalSize)} total`}
            />
            <StatCard
              label="Active connections"
              value={totalConnections}
            />
            <StatCard label="Accounts" value={users.length} />
            <Link
              to="/databases?noaccounts=1"
              className="flex h-full min-w-0 rounded-xl focus-visible:outline-2 focus-visible:outline-accent"
            >
              <StatCard
                label="Databases without accounts"
                value={databasesWithoutUsers}
                warning
              />
            </Link>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section aria-label="Databases" className={`${cardClass} overflow-hidden`}>
              <div className="flex items-center justify-between border-b border-white/[0.06] px-6 py-4">
                <h2 className="text-[18px] font-semibold tracking-tight text-zinc-50">
                  Databases
                </h2>
                <Link
                  to="/databases"
                  className="inline-flex items-center gap-1 text-[14px] font-medium text-accent transition hover:brightness-125 focus-visible:outline-2 focus-visible:outline-accent"
                >
                  View all
                  <ArrowRight size={14} aria-hidden="true" />
                </Link>
              </div>
              {previewDatabases.length === 0 ? (
                <p className="px-6 py-6 text-[14px] text-zinc-500">
                  No databases yet.
                </p>
              ) : (
                <ul className="divide-y divide-white/[0.06]">
                  {previewDatabases.map((database) => (
                    <li key={database.name} className="flex items-center gap-3 px-6 py-3.5">
                      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent/10 text-accent">
                        <Database size={15} aria-hidden="true" />
                      </span>
                      <Link
                        to={`/databases/${encodeURIComponent(database.name)}`}
                        className="min-w-0 flex-1 transition hover:text-accent focus-visible:outline-2 focus-visible:outline-accent"
                      >
                        <span className="block truncate font-mono text-[15px] font-medium text-zinc-100">
                          {database.name}
                        </span>
                        <span className="block truncate text-[14px] text-zinc-500">
                          {accountCountLabel(userCounts.get(database.name) ?? 0)}{" "}
                          · {formatBytes(database.size_bytes)} ·{" "}
                          {connectionCountLabel(database.connections)}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section aria-label="Users" className={`${cardClass} overflow-hidden`}>
              <div className="flex items-center justify-between border-b border-white/[0.06] px-6 py-4">
                <h2 className="text-[18px] font-semibold tracking-tight text-zinc-50">
                  Users
                </h2>
                <Link
                  to="/users"
                  className="inline-flex items-center gap-1 text-[14px] font-medium text-accent transition hover:brightness-125 focus-visible:outline-2 focus-visible:outline-accent"
                >
                  View all
                  <ArrowRight size={14} aria-hidden="true" />
                </Link>
              </div>
              {previewUsers.length === 0 ? (
                <p className="px-6 py-6 text-[14px] text-zinc-500">No users yet.</p>
              ) : (
                <ul className="divide-y divide-white/[0.06]">
                  {previewUsers.map((user) => (
                    <li key={user.username} className="flex items-center gap-3 px-6 py-3.5">
                      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-white/[0.06] text-[15px] font-semibold text-zinc-300">
                        {user.username.charAt(0).toUpperCase()}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-mono text-[15px] font-medium text-zinc-100">
                          {user.username}
                        </span>
                        <span className="block truncate font-mono text-[14px] text-zinc-500">
                          {user.database}
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </div>
      )}

      {isEmpty && (
        <EmptyState
          icon={Database}
          title="No databases yet"
          actionLabel="New database"
          onAction={() => drawer.open("database")}
          secondaryActionLabel="New user"
          onSecondaryAction={() => drawer.open("user")}
        />
      )}

      <CreateDrawer
        kind={drawer.kind}
        presetDatabase={drawer.presetDatabase}
        onClose={drawer.close}
        onSwitch={drawer.switchTo}
        onDatabaseCreated={(name) => {
          drawer.close();
          navigate(`/databases/${encodeURIComponent(name)}?create=user`);
        }}
      />
    </>
  );
}
