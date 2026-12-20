import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import {
  createUser,
  listDatabases,
  messageOf,
  type Database,
} from "../api";
import EmptyState from "../components/EmptyState";
import PageHeader from "../components/PageHeader";

export default function CreateUser() {
  const [databases, setDatabases] = useState<Database[] | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [database, setDatabase] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    let active = true;
    listDatabases()
      .then((items) => {
        if (!active) return;
        setDatabases(items);
      })
      .catch((cause: unknown) => {
        if (active) setError(messageOf(cause));
      });
    return () => {
      active = false;
    };
  }, []);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!username.trim() || !password || !database || busy) return;
    setBusy(true);
    try {
      await createUser({
        username: username.trim(),
        password,
        database,
      });
      navigate("/users", {
        replace: true,
        state: { notice: `User ${username.trim()} created.` },
      });
    } catch (cause) {
      setError(messageOf(cause));
      setBusy(false);
    }
  }

  const hasNoDatabases = databases !== null && databases.length === 0;

  return (
    <>
      <PageHeader
        title="New user"
        description="Create a login that connects to one database through PgBouncer."
        crumbs={[{ label: "Users", to: "/users" }, { label: "New" }]}
      />

      {error && <div className="banner error">{error}</div>}
      {databases === null && !error && <p className="muted">Loading databases…</p>}

      {hasNoDatabases && !error && (
        <EmptyState
          title="No databases yet"
          description="A user needs a database to connect to. Create one first."
          action={{ label: "New database", to: "/databases/new" }}
        />
      )}

      {databases !== null && databases.length > 0 && (
        <form className="form" onSubmit={(event) => void onSubmit(event)}>
          <div className="field">
            <label htmlFor="user-name">Username</label>
            <input
              id="user-name"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              autoComplete="off"
              required
            />
          </div>

          <div className="field">
            <label htmlFor="user-password">Password</label>
            <input
              id="user-password"
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="new-password"
              required
            />
          </div>

          <div className="field">
            <label htmlFor="user-database">Database</label>
            <select
              id="user-database"
              value={database}
              onChange={(event) => setDatabase(event.target.value)}
              required
            >
              <option value="" disabled>
                Select a database
              </option>
              {databases.map((item) => (
                <option key={item.name} value={item.name}>
                  {item.name}
                </option>
              ))}
            </select>
          </div>

          <div className="form-actions">
            <Link className="btn btn-secondary" to="/users">
              Cancel
            </Link>
            <button
              className="btn btn-primary"
              type="submit"
              disabled={!username.trim() || !password || !database || busy}
            >
              Create user
            </button>
          </div>
        </form>
      )}
    </>
  );
}
