import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import {
  deleteDatabase,
  listDatabases,
  messageOf,
  type Database,
} from "../api";
import ConfirmDialog from "../components/ConfirmDialog";
import EmptyState from "../components/EmptyState";
import PageHeader from "../components/PageHeader";

export default function Databases() {
  const [databases, setDatabases] = useState<Database[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const location = useLocation();

  useEffect(() => {
    const state = location.state as { notice?: string } | null;
    if (state?.notice) setNotice(state.notice);
  }, [location.state]);

  useEffect(() => {
    let active = true;
    listDatabases()
      .then((items) => {
        if (active) setDatabases(items);
      })
      .catch((cause: unknown) => {
        if (active) setError(messageOf(cause));
      });
    return () => {
      active = false;
    };
  }, []);

  async function confirmDelete() {
    if (pendingDelete === null) return;
    const name = pendingDelete;
    setBusy(true);
    try {
      await deleteDatabase(name);
      setDatabases((current) =>
        current === null ? null : current.filter((item) => item.name !== name),
      );
      setNotice(`Database ${name} deleted.`);
      setError(null);
      setPendingDelete(null);
    } catch (cause) {
      setError(messageOf(cause));
      setPendingDelete(null);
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
          <Link className="btn btn-primary" to="/databases/new">
            New database
          </Link>
        }
      />

      {notice && <div className="banner">{notice}</div>}
      {error && <div className="banner error">{error}</div>}

      {databases === null && !error && <p className="muted">Loading databases…</p>}

      {databases !== null && databases.length === 0 && !error && (
        <EmptyState
          title="No databases yet"
          description="Create a database before adding a user for an application."
          action={{ label: "New database", to: "/databases/new" }}
        />
      )}

      {databases !== null && databases.length > 0 && (
        <div className="card">
          <table>
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col" className="col-actions">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody>
              {databases.map((database) => (
                <tr key={database.name}>
                  <td>{database.name}</td>
                  <td className="col-actions">
                    <button
                      type="button"
                      className="btn btn-danger"
                      onClick={() => setPendingDelete(database.name)}
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {pendingDelete !== null && (
        <ConfirmDialog
          title="Delete database?"
          description={`Every table and row in ${pendingDelete} will be permanently removed. This cannot be undone.`}
          confirmLabel="Delete database"
          busy={busy}
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => void confirmDelete()}
        />
      )}
    </>
  );
}
