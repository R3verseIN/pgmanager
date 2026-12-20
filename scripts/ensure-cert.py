#!/usr/bin/env python3
"""Ensure a valid self-signed TLS cert exists. Missing or expired -> regenerate.

Only needs openssl and the filesystem; no database connection. Called by the
db container entrypoint on every start, before PostgreSQL begins accepting
connections, so PgBouncer and the app always find a cert that is still valid.
"""

import socket
import subprocess
import sys
from pathlib import Path

DATA_DIR = Path("/var/lib/postgresql/data")
CERT_FILE = DATA_DIR / "pgmanager.crt"
KEY_FILE = DATA_DIR / "pgmanager.key"


def is_valid() -> bool:
    if not CERT_FILE.exists() or not KEY_FILE.exists():
        return False
    result = subprocess.run(
        ["openssl", "x509", "-checkend", "0", "-noout", "-in", str(CERT_FILE)],
        capture_output=True,
    )
    return result.returncode == 0


def host_ip() -> str:
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"


def generate() -> None:
    san = ",".join(
        [
            "DNS:localhost",
            "DNS:pgmanager",
            "DNS:pgbouncer",
            "DNS:haproxy",
            "DNS:app",
            "IP:127.0.0.1",
            f"IP:{host_ip()}",
        ]
    )
    subject = "/C=US/ST=Local/L=Local/O=pgmanager/CN=pgmanager"
    subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-days", "3650", "-subj", subject,
            "-addext", f"subjectAltName={san}",
            "-keyout", str(KEY_FILE),
            "-out", str(CERT_FILE),
        ],
        check=True,
        capture_output=True,
    )
    KEY_FILE.chmod(0o600)
    CERT_FILE.chmod(0o644)
    print("ensure-cert: generated self-signed certificate (valid 10 years)")


def main() -> None:
    if is_valid():
        print("ensure-cert: existing certificate is valid")
        return
    generate()


if __name__ == "__main__":
    main()
