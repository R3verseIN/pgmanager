"""Local test setup — no Docker and no real database are needed."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

static_dir = Path(tempfile.mkdtemp(prefix="pgmanager-test-"))
(static_dir / "assets").mkdir()
(static_dir / "index.html").write_text("<!doctype html><html></html>")

os.environ.setdefault("STATIC_DIR", str(static_dir))
os.environ.setdefault("username", "admin")
os.environ.setdefault("password", "admin")
os.environ.setdefault("PGHOST", "db")
os.environ.setdefault("PGPORT", "5432")
os.environ.setdefault("PGUSER", "pgmanager")
os.environ.setdefault("PGDATABASE", "pgmanager")
os.environ.setdefault("COMPOSE_PROFILES", "lan")
os.environ.setdefault("NETWORK_EXTERNAL", "true")
os.environ.setdefault("PGMANAGER_HOST", "")

from backend.services import ratelimit  # noqa: E402
from backend.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def _clear_rate_limits():
    ratelimit.reset()
    yield
    ratelimit.reset()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
