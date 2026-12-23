#!/usr/bin/env python3
"""Explicitly list or delete legacy custom-format `.dump` backups from S3.

Dry-run by default. Never deletes anything unless `--apply` is passed.
Requires S3_BUCKET, S3_REGION, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY and
optionally S3_ENDPOINT_URL in the environment.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Sequence

import boto3
from botocore.config import Config

LEGACY_KEY_RE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_-]*/"
    r"[A-Za-z_][A-Za-z0-9_-]*-"
    r"\d{8}T\d{12}Z\.dump$"
)


def required_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Required environment variable '{name}' is not set")
    return value


def make_client():
    kwargs: dict[str, object] = {}
    endpoint = os.environ.get("S3_ENDPOINT_URL", "")
    if endpoint:
        kwargs["config"] = Config(s3={"addressing_style": "path"})
    return boto3.client(
        "s3",
        endpoint_url=endpoint or None,
        region_name=required_env("S3_REGION"),
        aws_access_key_id=required_env("S3_ACCESS_KEY_ID"),
        aws_secret_access_key=required_env("S3_SECRET_ACCESS_KEY"),
        **kwargs,
    )


def legacy_keys(client, bucket: str) -> list[str]:
    paginator = client.get_paginator("list_objects_v2")
    keys: list[str] = []
    for page in paginator.paginate(Bucket=bucket):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            if isinstance(key, str) and LEGACY_KEY_RE.fullmatch(key):
                keys.append(key)
    return sorted(keys)


def delete_keys(client, bucket: str, keys: Sequence[str]) -> None:
    for start in range(0, len(keys), 1000):
        batch = keys[start : start + 1000]
        response = client.delete_objects(
            Bucket=bucket,
            Delete={
                "Objects": [{"Key": key} for key in batch],
                "Quiet": True,
            },
        )
        errors = response.get("Errors", [])
        if errors:
            first = errors[0]
            raise RuntimeError(
                f"Deleting legacy backup {first.get('Key')} failed: "
                f"{first.get('Code')}: {first.get('Message')}"
            )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually delete the listed legacy objects (default is dry-run).",
    )
    args = parser.parse_args(argv)

    bucket = required_env("S3_BUCKET")
    client = make_client()
    keys = legacy_keys(client, bucket)
    if not keys:
        print("No legacy .dump backup objects found.")
        return 0
    print(f"Found {len(keys)} legacy .dump backup object(s) in s3://{bucket}:")
    for key in keys:
        print(f"  {key}")
    if not args.apply:
        print("Dry run only; pass --apply to delete these objects.")
        return 0
    delete_keys(client, bucket, keys)
    print(f"Deleted {len(keys)} legacy backup object(s).")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as cause:
        print(f"purge-legacy-backups: {cause}", file=sys.stderr)
        raise SystemExit(1)
