import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { createDatabase, messageOf } from "../api";
import PageHeader from "../components/PageHeader";

export default function CreateDatabase() {
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = name.trim();
    if (!value || busy) return;
    setBusy(true);
    try {
      await createDatabase(value);
      navigate("/databases", {
        replace: true,
        state: { notice: `Database ${value} created.` },
      });
    } catch (cause) {
      setError(messageOf(cause));
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="New database"
        description="Create an empty PostgreSQL database."
        crumbs={[{ label: "Databases", to: "/databases" }, { label: "New" }]}
      />

      {error && <div className="banner error">{error}</div>}

      <form className="form" onSubmit={(event) => void onSubmit(event)}>
        <div className="field">
          <label htmlFor="database-name">Name</label>
          <input
            id="database-name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="orders"
            autoComplete="off"
            required
          />
          <span className="hint">
            Letters, numbers, underscores and hyphens. System databases cannot be
            used.
          </span>
        </div>

        <div className="form-actions">
          <Link className="btn btn-secondary" to="/databases">
            Cancel
          </Link>
          <button className="btn btn-primary" type="submit" disabled={!name.trim() || busy}>
            Create database
          </button>
        </div>
      </form>
    </>
  );
}
