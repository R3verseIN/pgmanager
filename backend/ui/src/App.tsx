import { useCallback, useEffect, useState } from "react";

interface Database {
  name: string;
}

interface ManagedUser {
  username: string;
  database: string;
}

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    const body: unknown = await response.json();
    if (typeof body !== "object" || body === null || !("detail" in body)) {
      throw new Error("Server returned an error without a detail message");
    }
    throw new Error(String((body as { detail: unknown }).detail));
  }
  return (await response.json()) as T;
}

function messageOf(cause: unknown): string {
  return cause instanceof Error ? cause.message : String(cause);
}

const inputClass =
  "w-full rounded-lg border border-[#262626] bg-[#1c1c1c] px-3 py-2 text-sm text-white outline-none placeholder:text-[#666666] focus:border-[#0099ff]";
const buttonClass =
  "rounded-lg bg-[#0099ff] px-4 py-2 text-sm font-medium text-black transition-opacity hover:opacity-90 disabled:opacity-40";
const dangerClass =
  "rounded-md border border-red-900 px-2 py-1 text-xs text-red-300 hover:bg-red-950/60";

export default function App() {
  const [databases, setDatabases] = useState<Database[]>([]);
  const [users, setUsers] = useState<ManagedUser[]>([]);
  const [dbName, setDbName] = useState("");
  const [form, setForm] = useState({ username: "", password: "", database: "" });
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [dbs, managed] = await Promise.all([
        api<Database[]>("/api/databases"),
        api<ManagedUser[]>("/api/users"),
      ]);
      setDatabases(dbs);
      setUsers(managed);
      setError(null);
    } catch (cause) {
      setError(messageOf(cause));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function act(task: () => Promise<void>, success: string): Promise<void> {
    try {
      await task();
      setNotice(success);
      setError(null);
      await load();
    } catch (cause) {
      setNotice(null);
      setError(messageOf(cause));
    }
  }

  function createDatabase(): void {
    const name = dbName.trim();
    if (!name) return;
    void act(async () => {
      await api("/api/databases", {
        method: "POST",
        body: JSON.stringify({ name }),
      });
    }, `Database ${name} created`);
    setDbName("");
  }

  function createUser(): void {
    const { username, password, database } = form;
    if (!username.trim() || !password || !database) return;
    void act(async () => {
      await api("/api/users", {
        method: "POST",
        body: JSON.stringify({
          username: username.trim(),
          password,
          database,
        }),
      });
    }, `User ${username.trim()} created`);
    setForm((current) => ({ ...current, username: "", password: "" }));
  }

  function removeDatabase(name: string): void {
    void act(async () => {
      await api(`/api/databases/${encodeURIComponent(name)}`, {
        method: "DELETE",
      });
    }, `Database ${name} deleted`);
  }

  function removeUser(username: string): void {
    void act(async () => {
      await api(`/api/users/${encodeURIComponent(username)}`, {
        method: "DELETE",
      });
    }, `User ${username} deleted`);
  }

  return (
    <main className="mx-auto max-w-5xl space-y-6 p-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold">pgmanager</h1>
        <p className="text-sm text-[#999999]">
          Create databases and users. External apps connect through PgBouncer
          only — the raw database is never exposed.
        </p>
      </header>

      {error !== null && (
        <div className="rounded-lg border border-red-900 bg-red-950/40 p-3 text-sm text-red-200">
          {error}
        </div>
      )}
      {notice !== null && (
        <div className="rounded-lg border border-emerald-900 bg-emerald-950/40 p-3 text-sm text-emerald-200">
          {notice}
        </div>
      )}

      <section className="grid gap-6 md:grid-cols-2">
        <div className="space-y-4 rounded-xl border border-[#262626] bg-[#141414] p-5">
          <h2 className="text-lg font-medium">Create database</h2>
          <label className="block space-y-2 text-sm text-[#999999]">
            Database name
            <input
              className={inputClass}
              value={dbName}
              onChange={(event) => setDbName(event.target.value)}
              placeholder="my_app_db"
            />
          </label>
          <button className={buttonClass} type="button" onClick={createDatabase}>
            Create database
          </button>
        </div>

        <div className="space-y-4 rounded-xl border border-[#262626] bg-[#141414] p-5">
          <h2 className="text-lg font-medium">Create user</h2>
          <label className="block space-y-2 text-sm text-[#999999]">
            Username
            <input
              className={inputClass}
              value={form.username}
              onChange={(event) =>
                setForm((current) => ({ ...current, username: event.target.value }))
              }
              placeholder="my_app_user"
            />
          </label>
          <label className="block space-y-2 text-sm text-[#999999]">
            Password
            <input
              className={inputClass}
              type="password"
              value={form.password}
              onChange={(event) =>
                setForm((current) => ({ ...current, password: event.target.value }))
              }
              placeholder="secret"
            />
          </label>
          <label className="block space-y-2 text-sm text-[#999999]">
            Database
            <select
              className={inputClass}
              value={form.database}
              onChange={(event) =>
                setForm((current) => ({ ...current, database: event.target.value }))
              }
            >
              <option value="" disabled>
                {databases.length === 0
                  ? "Create a database first"
                  : "Select a database"}
              </option>
              {databases.map((database) => (
                <option key={database.name} value={database.name}>
                  {database.name}
                </option>
              ))}
            </select>
          </label>
          <button className={buttonClass} type="button" onClick={createUser}>
            Create user
          </button>
        </div>
      </section>

      <section className="grid gap-6 md:grid-cols-2">
        <div className="rounded-xl border border-[#262626] bg-[#141414] p-5">
          <h2 className="mb-4 text-lg font-medium">Databases</h2>
          {databases.length === 0 ? (
            <p className="text-sm text-[#999999]">None yet.</p>
          ) : (
            <ul className="space-y-2">
              {databases.map((database) => (
                <li
                  key={database.name}
                  className="flex items-center justify-between rounded-lg bg-[#1c1c1c] px-3 py-2 text-sm"
                >
                  <span>{database.name}</span>
                  <button
                    className={dangerClass}
                    type="button"
                    onClick={() => removeDatabase(database.name)}
                  >
                    Delete
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-[#262626] bg-[#141414] p-5">
          <h2 className="mb-4 text-lg font-medium">Users</h2>
          {users.length === 0 ? (
            <p className="text-sm text-[#999999]">None yet.</p>
          ) : (
            <ul className="space-y-2">
              {users.map((user) => (
                <li
                  key={user.username}
                  className="flex items-center justify-between rounded-lg bg-[#1c1c1c] px-3 py-2 text-sm"
                >
                  <span>
                    {user.username} <span className="text-[#999999]">→ {user.database}</span>
                  </span>
                  <button
                    className={dangerClass}
                    type="button"
                    onClick={() => removeUser(user.username)}
                  >
                    Delete
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </main>
  );
}
