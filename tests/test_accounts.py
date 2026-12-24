from __future__ import annotations

import pytest
from psycopg2 import sql

from backend.services import accounts


def _render(query: object) -> str:
    if isinstance(query, str):
        return query
    if isinstance(query, sql.Composed):
        return "".join(_render(part) for part in query._wrapped)
    if isinstance(query, sql.Identifier):
        return ".".join('"' + part.replace('"', '""') + '"' for part in query._wrapped)
    if isinstance(query, sql.SQL):
        return query.string
    return str(query)


class FakeRun:
    def __init__(self, responses=()):
        self.responses = list(responses)
        self.calls: list[tuple[str, object, dict]] = []

    def __call__(self, query, params=None, **kwargs):
        text = _render(query)
        self.calls.append((text, params, kwargs))
        for matches, result in self.responses:
            if matches(text, params):
                return result
        return []

    def texts(self) -> list[str]:
        return [text for text, _, _ in self.calls]


def test_database_owner_reads_pg_database(monkeypatch):
    fake = FakeRun([(lambda text, params: "FROM pg_database d" in text, [("alice",)])])
    monkeypatch.setattr(accounts.db, "run", fake)

    assert accounts.database_owner("appdb") == "alice"
    assert fake.calls[0][1] == ("appdb",)


def test_database_owner_rejects_missing_database(monkeypatch):
    monkeypatch.setattr(accounts.db, "run", FakeRun())

    with pytest.raises(ValueError, match="Database not found"):
        accounts.database_owner("missing")


def test_sync_database_first_full_account_takes_ownership(monkeypatch):
    fake = FakeRun(
        [
            (lambda text, params: "FROM pg_database d" in text, [("pgmanager",)]),
            (
                lambda text, params: "FROM managed_users" in text,
                [("alice", "full"), ("bob", "app")],
            ),
        ]
    )
    monkeypatch.setattr(accounts.db, "run", fake)

    accounts.sync_database("appdb")

    texts = fake.texts()
    assert any('ALTER DATABASE "appdb" OWNER TO "alice"' in text for text in texts)
    assert not any('GRANT "pgmanager" TO "alice"' in text for text in texts)
    assert any('GRANT CONNECT ON DATABASE "appdb" TO "bob"' in text for text in texts)
    assert any(
        "ALTER DEFAULT PRIVILEGES FOR ROLE \"alice\"" in text
        and 'TO "bob"' in text
        for text in texts
    )


def test_sync_database_second_full_account_joins_owner_role(monkeypatch):
    fake = FakeRun(
        [
            (lambda text, params: "FROM pg_database d" in text, [("alice",)]),
            (
                lambda text, params: "FROM managed_users" in text,
                [("alice", "full"), ("bob", "full")],
            ),
        ]
    )
    monkeypatch.setattr(accounts.db, "run", fake)

    accounts.sync_database("appdb")

    texts = fake.texts()
    assert any(text == 'GRANT "alice" TO "bob"' for text in texts)
    assert not any("ALTER DATABASE" in text for text in texts)


def test_remove_account_owner_promotes_other_full_account(monkeypatch):
    fake = FakeRun(
        [
            (lambda text, params: "SELECT 1 FROM pg_database" in text, [("1",)]),
            (lambda text, params: "FROM pg_database d" in text, [("alice",)]),
            (lambda text, params: "SELECT username FROM managed_users" in text, [("bob",)]),
        ]
    )
    monkeypatch.setattr(accounts.db, "run", fake)
    synced: list[str] = []
    monkeypatch.setattr(accounts, "sync_database", lambda database: synced.append(database))

    accounts.remove_account("appdb", "alice")

    texts = fake.texts()
    assert any('ALTER DATABASE "appdb" OWNER TO "bob"' in text for text in texts)
    assert any('DROP OWNED BY "alice"' in text for text in texts)
    assert any('DROP ROLE IF EXISTS "alice"' in text for text in texts)
    assert any("DELETE FROM managed_users" in text for text in texts)
    assert synced == ["appdb"]


def test_remove_account_owner_without_replacement_returns_to_pgmanager(monkeypatch):
    fake = FakeRun(
        [
            (lambda text, params: "SELECT 1 FROM pg_database" in text, [("1",)]),
            (lambda text, params: "FROM pg_database d" in text, [("alice",)]),
            (lambda text, params: "SELECT username FROM managed_users" in text, []),
        ]
    )
    monkeypatch.setattr(accounts.db, "run", fake)
    synced: list[str] = []
    monkeypatch.setattr(accounts, "sync_database", lambda database: synced.append(database))

    accounts.remove_account("appdb", "alice")

    texts = fake.texts()
    assert any(
        f'ALTER DATABASE "appdb" OWNER TO "{accounts.config.PGUSER}"' in text
        for text in texts
    )
    assert synced == ["appdb"]


def test_remove_account_non_owner_keeps_ownership(monkeypatch):
    fake = FakeRun(
        [
            (lambda text, params: "SELECT 1 FROM pg_database" in text, [("1",)]),
            (lambda text, params: "FROM pg_database d" in text, [("alice",)]),
        ]
    )
    monkeypatch.setattr(accounts.db, "run", fake)
    synced: list[str] = []
    monkeypatch.setattr(accounts, "sync_database", lambda database: synced.append(database))

    accounts.remove_account("appdb", "bob")

    texts = fake.texts()
    assert not any("ALTER DATABASE" in text for text in texts)
    assert any('DROP OWNED BY "bob"' in text for text in texts)
    assert any('DROP ROLE IF EXISTS "bob"' in text for text in texts)
    assert synced == []


def test_restore_access_restores_previous_owner(monkeypatch):
    events: list[tuple] = []
    monkeypatch.setattr(accounts, "database_owner", lambda database: "pgmanager")
    monkeypatch.setattr(
        accounts,
        "transfer_ownership",
        lambda database, to_user, from_user=None: events.append(
            ("transfer", database, to_user, from_user)
        ),
    )
    monkeypatch.setattr(
        accounts, "sync_database", lambda database: events.append(("sync", database))
    )

    accounts.restore_access("appdb", "alice")

    assert events == [
        ("transfer", "appdb", "alice", None),
        ("sync", "appdb"),
    ]


def test_restore_access_keeps_owner_when_unchanged(monkeypatch):
    events: list[tuple] = []
    monkeypatch.setattr(accounts, "database_owner", lambda database: "alice")
    monkeypatch.setattr(
        accounts,
        "transfer_ownership",
        lambda database, to_user, from_user=None: events.append(
            ("transfer", database, to_user)
        ),
    )
    monkeypatch.setattr(
        accounts, "sync_database", lambda database: events.append(("sync", database))
    )

    accounts.restore_access("appdb", "alice")

    assert events == [("sync", "appdb")]
