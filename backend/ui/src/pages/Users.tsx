import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";

import { deleteUser, listUsers, messageOf, type ManagedUser } from "../api";
import ConfirmDialog from "../components/ConfirmDialog";
import EmptyState from "../components/EmptyState";
import PageHeader from "../components/PageHeader";

export default function Users() {
  const [users, setUsers] = useState<ManagedUser[] | null>(null);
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
    listUsers()
      .then((items) => {
        if (active) setUsers(items);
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
    const username = pendingDelete;
    setBusy(true);
    try {
      await deleteUser(username);
      setUsers((current) =>
        current === null
          ? null
          : current.filter((item) => item.username !== username),
      );
      setNotice(`User ${username} deleted.`);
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
        title="Users"
        description="PostgreSQL logins that applications use to connect through PgBouncer."
        actions={
          <Link className="btn btn-primary" to="/users/new">
            New user
          </Link>
        }
      />

      {notice && <div className="banner">{notice}</div>}
      {error && <div className="banner error">{error}</div>}

      {users === null && !error && <p className="muted">Loading users…</p>}

      {users !== null && users.length === 0 && !error && (
        <EmptyState
          title="No users yet"
          description="Create a user to give an application credentials for one database."
          action={{ label: "New user", to: "/users/new" }}
        />
      )}

      {users !== null && users.length > 0 && (
        <div className="card">
          <table>
            <thead>
              <tr>
                <th scope="col">User</th>
                <th scope="col">Database</th>
                <th scope="col" className="col-actions">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody>
              {users.map((user) => (
                <tr key={user.username}>
                  <td>{user.username}</td>
                  <td className="muted">{user.database}</td>
                  <td className="col-actions">
                    <button
                      type="button"
                      className="btn btn-danger"
                      onClick={() => setPendingDelete(user.username)}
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
          title="Delete user?"
          description={`The login ${pendingDelete} will be removed. Applications using it will lose access immediately.`}
          confirmLabel="Delete user"
          busy={busy}
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => void confirmDelete()}
        />
      )}
    </>
  );
}
