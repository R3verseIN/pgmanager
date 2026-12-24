from __future__ import annotations

from datetime import datetime, timezone

import pytest

from backend import config
from backend.services import health as health_service
from backend.services.backup import errors as backup_errors
from backend.services.backup import schedules, storage


@pytest.fixture
def authed_client(client):
    response = client.post(
        "/api/auth/login", json={"username": "admin", "password": "admin"}
    )
    assert response.status_code == 200
    return client


def test_health_status_requires_auth(client):
    assert client.get("/api/health").status_code == 401


def test_health_status_disabled_and_missing_certificate(authed_client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "BACKUP_ENABLED", False)
    monkeypatch.setattr(config, "CERT_PATH", tmp_path / "missing.crt")
    monkeypatch.setattr(config, "BACKUP_SCHEDULES_PATH", tmp_path / "schedules.json")

    response = authed_client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["s3"] == {"status": "disabled", "bucket": "", "error": None}
    assert body["backups"]["status"] == "disabled"
    assert body["backups"]["backup_count"] is None
    assert body["schedules"] == {"total": 0, "failed": [], "error": None}
    assert body["certificate"]["status"] == "missing"
    assert body["checked_at"].endswith("Z")


def test_health_status_ok_reports_storage_schedules_and_certificate(
    authed_client, monkeypatch, tmp_path
):
    future = datetime(2027, 2, 1, tzinfo=timezone.utc)
    now = datetime(2026, 12, 24, tzinfo=timezone.utc)
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(config, "S3_BUCKET", "test-bucket")
    monkeypatch.setattr(config, "CERT_PATH", tmp_path / "exists.crt")
    config.CERT_PATH.write_text("dummy")
    monkeypatch.setattr(health_service, "_now", lambda: now)
    monkeypatch.setattr(
        health_service, "_read_certificate_expiry", lambda path: future
    )
    monkeypatch.setattr(
        storage,
        "storage_health",
        lambda: {
            "backup_count": 3,
            "total_size_bytes": 1234,
            "latest_backup_at": "2026-12-24T01:00:00Z",
        },
    )
    monkeypatch.setattr(
        schedules,
        "get_schedules",
        lambda: {
            "appdb": {
                "interval_minutes": 60,
                "keep": 2,
                "encrypt": False,
                "last_run_at": None,
                "last_attempt_at": "2026-12-24T02:00:00Z",
                "last_status": "failed",
                "last_error": "pg_dump failed",
            }
        },
    )

    response = authed_client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["s3"] == {
        "status": "ok",
        "bucket": "test-bucket",
        "error": None,
    }
    assert body["backups"] == {
        "status": "ok",
        "backup_count": 3,
        "total_size_bytes": 1234,
        "latest_backup_at": "2026-12-24T01:00:00Z",
        "error": None,
    }
    assert body["schedules"] == {
        "total": 1,
        "failed": [
            {
                "database": "appdb",
                "last_attempt_at": "2026-12-24T02:00:00Z",
                "last_error": "pg_dump failed",
            }
        ],
        "error": None,
    }
    assert body["certificate"] == {
        "status": "ok",
        "expires_at": "2027-02-01T00:00:00Z",
        "days_remaining": 39,
        "error": None,
    }


def test_health_status_reports_s3_error(authed_client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "BACKUP_ENABLED", True)
    monkeypatch.setattr(config, "S3_BUCKET", "test-bucket")
    monkeypatch.setattr(config, "CERT_PATH", tmp_path / "missing.crt")
    monkeypatch.setattr(config, "BACKUP_SCHEDULES_PATH", tmp_path / "schedules.json")
    monkeypatch.setattr(
        storage,
        "storage_health",
        lambda: (_ for _ in ()).throw(
            backup_errors.BackupError("Checking S3 connectivity failed: timeout")
        ),
    )

    response = authed_client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["s3"] == {
        "status": "error",
        "bucket": "test-bucket",
        "error": "Checking S3 connectivity failed: timeout",
    }
    assert body["backups"]["status"] == "error"
    assert body["backups"]["error"] == "Checking S3 connectivity failed: timeout"


def test_health_status_certificate_expiry_states(monkeypatch, tmp_path):
    now = datetime(2026, 12, 24, tzinfo=timezone.utc)
    path = tmp_path / "cert.crt"
    path.write_text("dummy")
    monkeypatch.setattr(config, "CERT_PATH", path)

    monkeypatch.setattr(
        health_service,
        "_read_certificate_expiry",
        lambda _: datetime(2027, 1, 10, tzinfo=timezone.utc),
    )
    warning = health_service._certificate_health(now)
    assert warning["status"] == "warning"
    assert warning["days_remaining"] == 17

    monkeypatch.setattr(
        health_service,
        "_read_certificate_expiry",
        lambda _: datetime(2026, 12, 23, tzinfo=timezone.utc),
    )
    expired = health_service._certificate_health(now)
    assert expired["status"] == "expired"
    assert expired["days_remaining"] == -1
