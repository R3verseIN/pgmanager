#!/usr/bin/env python3
"""Export the FastAPI OpenAPI schema for Orval client generation."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="pgmanager-openapi-") as static_dir:
        static_root = Path(static_dir)
        (static_root / "assets").mkdir()
        (static_root / "index.html").write_text("<!doctype html><html></html>")

        # The schema is independent of deployment configuration: provide the
        # required values explicitly instead of reading the local .env.
        os.environ.update(
            {
                "STATIC_DIR": str(static_root),
                "username": "schema-export",
                "password": "schema-export",
                "PGHOST": "localhost",
                "PGPORT": "5432",
                "PGUSER": "schema-export",
                "PGDATABASE": "pgmanager",
                "COMPOSE_PROFILES": "lan",
                "NETWORK_EXTERNAL": "true",
                "PGMANAGER_HOST": "",
            }
        )
        for name in (
            "S3_BUCKET",
            "S3_REGION",
            "S3_ACCESS_KEY_ID",
            "S3_SECRET_ACCESS_KEY",
            "S3_ENDPOINT_URL",
            "BACKUP_ENCRYPTION_KEY",
            "BACKUP_TEMP_DIR",
            "BACKUP_WORKERS",
        ):
            os.environ.pop(name, None)

        from backend.main import app

        schema = app.openapi()

    target = ROOT / "backend" / "ui" / "openapi.json"
    target.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
