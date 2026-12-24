import pytest

from backend import config
from backend.models import PgBouncerTuning
from backend.services import pgbouncer
from backend.services.pgbouncer import BASE_RULES, render_hba


def test_hba_has_no_users_by_default():
    hba = render_hba([])
    assert hba.startswith(BASE_RULES)
    assert hba.endswith(
        "host all all ::0/0 reject\n"
    )


def test_hba_allows_each_user_from_any_ip():
    hba = render_hba([("alice", "appdb"), ("bob", "otherdb")])
    assert "host appdb alice 0.0.0.0/0 scram-sha-256" in hba
    assert "host appdb alice ::0/0 scram-sha-256" in hba
    assert "host otherdb bob 0.0.0.0/0 scram-sha-256" in hba
    assert "host otherdb bob ::0/0 scram-sha-256" in hba


def test_hba_ends_with_catch_all_reject():
    hba = render_hba([("alice", "appdb")])
    assert hba.rstrip().endswith(
        "host all all 0.0.0.0/0 reject\nhost all all ::0/0 reject"
    )


def test_render_tuning_ini_contains_every_field():
    tuning = PgBouncerTuning(
        max_client_conn=250,
        default_pool_size=30,
        min_pool_size=5,
        reserve_pool_size=10,
        reserve_pool_timeout=7,
        server_idle_timeout=900,
        server_lifetime=1800,
        query_wait_timeout=90,
    )
    rendered = pgbouncer.render_tuning_ini(tuning)
    for field, value in tuning.model_dump().items():
        assert f"{field} = {value}" in rendered


def test_load_tuning_uses_defaults_when_missing_and_is_strict(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PGBOUNCER_TUNING_PATH", tmp_path / "tuning.json")
    assert pgbouncer.load_tuning() == PgBouncerTuning()
    config.PGBOUNCER_TUNING_PATH.write_text('{"default_pool_size": 30}')
    with pytest.raises(pgbouncer.PgBouncerError, match="Invalid PgBouncer tuning"):
        pgbouncer.load_tuning()


def test_save_tuning_writes_files_reloads_and_verifies(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PGBOUNCER_TUNING_PATH", tmp_path / "tuning.json")
    monkeypatch.setattr(config, "PGBOUNCER_TUNING_INCLUDE", tmp_path / "tuning.ini")
    tuning = PgBouncerTuning(default_pool_size=40, min_pool_size=5)
    monkeypatch.setattr(pgbouncer, "reload", lambda: None)
    monkeypatch.setattr(
        pgbouncer, "_read_runtime_tuning", lambda: tuning.model_dump()
    )

    result = pgbouncer.save_tuning(tuning)

    assert result == tuning
    assert pgbouncer.load_tuning() == tuning
    assert "default_pool_size = 40" in config.PGBOUNCER_TUNING_INCLUDE.read_text()


def test_save_tuning_rolls_back_when_pgbouncer_does_not_apply(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PGBOUNCER_TUNING_PATH", tmp_path / "tuning.json")
    monkeypatch.setattr(config, "PGBOUNCER_TUNING_INCLUDE", tmp_path / "tuning.ini")
    previous = PgBouncerTuning(default_pool_size=25)
    config.PGBOUNCER_TUNING_PATH.write_text(
        pgbouncer.json.dumps(previous.model_dump()) + "\n"
    )
    config.PGBOUNCER_TUNING_INCLUDE.write_text(pgbouncer.render_tuning_ini(previous))
    reload_calls: list[int] = []
    monkeypatch.setattr(pgbouncer, "reload", lambda: reload_calls.append(1))
    monkeypatch.setattr(
        pgbouncer, "_read_runtime_tuning", lambda: previous.model_dump()
    )

    with pytest.raises(pgbouncer.PgBouncerError, match="did not apply"):
        pgbouncer.save_tuning(PgBouncerTuning(default_pool_size=40))

    assert pgbouncer.load_tuning() == previous
    assert "default_pool_size = 25" in config.PGBOUNCER_TUNING_INCLUDE.read_text()
    assert len(reload_calls) == 2


def test_tuning_api_round_trip_validation_and_auth(client, monkeypatch, tmp_path):
    assert client.get("/api/pgbouncer/tuning").status_code == 401
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "admin"}
    )
    assert response.status_code == 200
    monkeypatch.setattr(config, "PGBOUNCER_TUNING_PATH", tmp_path / "tuning.json")
    monkeypatch.setattr(config, "PGBOUNCER_TUNING_INCLUDE", tmp_path / "tuning.ini")
    monkeypatch.setattr(pgbouncer, "reload", lambda: None)
    monkeypatch.setattr(
        pgbouncer,
        "_read_runtime_tuning",
        lambda: pgbouncer.load_tuning().model_dump(),
    )

    assert client.get("/api/pgbouncer/tuning").json() == PgBouncerTuning().model_dump()

    payload = {
        "max_client_conn": 250,
        "default_pool_size": 30,
        "min_pool_size": 5,
        "reserve_pool_size": 10,
        "reserve_pool_timeout": 7,
        "server_idle_timeout": 900,
        "server_lifetime": 1800,
        "query_wait_timeout": 90,
    }
    response = client.put("/api/pgbouncer/tuning", json=payload)
    assert response.status_code == 200
    assert response.json() == payload
    assert client.get("/api/pgbouncer/tuning").json() == payload

    response = client.put(
        "/api/pgbouncer/tuning",
        json={**payload, "min_pool_size": 40},
    )
    assert response.status_code == 422
    assert response.json() == {
        "detail": "min_pool_size cannot be greater than default_pool_size"
    }
