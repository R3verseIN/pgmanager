import { ArrowRight, Database, Plus } from "lucide-react";
import { Link } from "react-router-dom";

import CreateDrawer from "../components/CreateDrawer";
import ErrorState from "../components/ErrorState";
import PageHeader from "../components/PageHeader";
import { SkeletonStats } from "../components/Skeleton";
import { useData } from "../lib/data";
import { userCountLabel } from "../lib/text";
import { btnPrimary, cardClass } from "../lib/ui";
import { useCreateDrawer } from "../lib/useCreateDrawer";

function StatCard({
  label,
  value,
  warning,
}: {
  label: string;
  value: number;
  warning?: boolean;
}) {
  return (
    <div className={`${cardClass} px-5 py-5`}>
      <p className="text-[13px] text-zinc-500">{label}</p>
      <p
        className={`mt-2 text-[30px] leading-none font-semibold tracking-tight tabular-nums ${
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

  const userCounts = new Map<string, number>();
  for (const user of users ?? []) {
    userCounts.set(user.database, (userCounts.get(user.database) ?? 0) + 1);
  }
  const databasesWithoutUsers =
    databases?.filter((database) => !userCounts.has(database.name)).length ?? 0;

  const previewDatabases = databases?.slice(0, 6) ?? [];
  const previewUsers = users?.slice(0, 6) ?? [];

  const isEmpty =
    databases !== null && users !== null && databases.length === 0 && users.length === 0;

  return (
    <>
      <PageHeader
        title="Overview"
        description="PostgreSQL databases and the logins applications use to reach them through PgBouncer."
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
              New user
            </button>
          </>
        }
      />

      {loading && databases === null && <SkeletonStats />}

      {error !== null && databases === null && !loading && (
        <ErrorState message={error} onRetry={refresh} />
      )}

      {databases !== null && users !== null && !isEmpty && (
        <div className="flex flex-col gap-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <StatCard label="Databases" value={databases.length} />
            <StatCard label="Users" value={users.length} />
            <StatCard
              label="Databases without users"
              value={databasesWithoutUsers}
              warning
            />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section aria-label="Databases" className={`${cardClass} overflow-hidden`}>
              <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-4">
                <h2 className="text-[15px] font-semibold tracking-tight text-zinc-50">
                  Databases
                </h2>
                <Link
                  to="/databases"
                  className="inline-flex items-center gap-1 text-[13px] font-medium text-accent transition hover:brightness-125 focus-visible:outline-2 focus-visible:outline-accent"
                >
                  View all
                  <ArrowRight size={14} aria-hidden="true" />
                </Link>
              </div>
              {previewDatabases.length === 0 ? (
                <p className="px-5 py-6 text-[13px] text-zinc-500">
                  No databases yet.
                </p>
              ) : (
                <ul className="divide-y divide-white/[0.06]">
                  {previewDatabases.map((database) => (
                    <li key={database.name} className="flex items-center gap-3 px-5 py-3.5">
                      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent/10 text-accent">
                        <Database size={15} aria-hidden="true" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-mono text-[13px] font-medium text-zinc-100">
                          {database.name}
                        </span>
                        <span className="block text-xs text-zinc-500">
                          {userCountLabel(userCounts.get(database.name) ?? 0)}
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section aria-label="Users" className={`${cardClass} overflow-hidden`}>
              <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-4">
                <h2 className="text-[15px] font-semibold tracking-tight text-zinc-50">
                  Users
                </h2>
                <Link
                  to="/users"
                  className="inline-flex items-center gap-1 text-[13px] font-medium text-accent transition hover:brightness-125 focus-visible:outline-2 focus-visible:outline-accent"
                >
                  View all
                  <ArrowRight size={14} aria-hidden="true" />
                </Link>
              </div>
              {previewUsers.length === 0 ? (
                <p className="px-5 py-6 text-[13px] text-zinc-500">No users yet.</p>
              ) : (
                <ul className="divide-y divide-white/[0.06]">
                  {previewUsers.map((user) => (
                    <li key={user.username} className="flex items-center gap-3 px-5 py-3.5">
                      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-white/[0.06] text-[13px] font-semibold text-zinc-300">
                        {user.username.charAt(0).toUpperCase()}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-mono text-[13px] font-medium text-zinc-100">
                          {user.username}
                        </span>
                        <span className="block truncate font-mono text-xs text-zinc-500">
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
        <div className="rounded-xl border border-dashed border-white/10 bg-white/[0.015] px-6 py-12">
          <ol className="mx-auto flex max-w-md flex-col gap-5">
            <li className="flex items-start gap-3.5">
              <span className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-accent/15 text-[13px] font-semibold text-accent">
                1
              </span>
              <div>
                <p className="text-[14px] font-medium text-zinc-100">
                  Create a database
                </p>
                <p className="mt-0.5 text-[13px] leading-relaxed text-zinc-400">
                  An application connects to one database. Create it first.
                </p>
                <button
                  type="button"
                  onClick={() => drawer.open("database")}
                  className="mt-2 inline-flex items-center gap-1 text-[13px] font-medium text-accent transition hover:brightness-125 focus-visible:outline-2 focus-visible:outline-accent"
                >
                  <Plus size={14} aria-hidden="true" />
                  New database
                </button>
              </div>
            </li>
            <li className="flex items-start gap-3.5">
              <span className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-accent/15 text-[13px] font-semibold text-accent">
                2
              </span>
              <div>
                <p className="text-[14px] font-medium text-zinc-100">Create a user</p>
                <p className="mt-0.5 text-[13px] leading-relaxed text-zinc-400">
                  Give the application a username and password for that database.
                </p>
                <button
                  type="button"
                  onClick={() => drawer.open("user")}
                  className="mt-2 inline-flex items-center gap-1 text-[13px] font-medium text-accent transition hover:brightness-125 focus-visible:outline-2 focus-visible:outline-accent"
                >
                  <Plus size={14} aria-hidden="true" />
                  New user
                </button>
              </div>
            </li>
          </ol>
        </div>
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
