from __future__ import annotations

import gzip
import io
import os

import pytest

from backend import config
from backend.services.backup import crypto


def _encrypted_stream(data: bytes, key: bytes) -> bytes:
    output = io.BytesIO()
    with crypto.EncryptingWriter(output, key) as writer:
        writer.write(data)
    return output.getvalue()


def test_secretstream_encrypt_decrypt_round_trip_across_chunks():
    key = bytes.fromhex("11" * 32)
    data = os.urandom(crypto.CHUNK_SIZE * 2 + 12345)
    encrypted = _encrypted_stream(data, key)

    assert len(encrypted) > crypto.CHUNK_SIZE
    reader = crypto.DecryptingReader(io.BytesIO(encrypted), key)
    decrypted = reader.read()
    assert decrypted == data


def test_secretstream_detects_wrong_key_corruption_truncation_and_trailing():
    key = bytes.fromhex("11" * 32)
    other_key = bytes.fromhex("22" * 32)
    data = os.urandom(crypto.CHUNK_SIZE + 100)
    encrypted = _encrypted_stream(data, key)

    with pytest.raises(crypto.BackupCryptoError, match="wrong BACKUP_ENCRYPTION_KEY"):
        crypto.DecryptingReader(io.BytesIO(encrypted), other_key).read()

    mutated = bytearray(encrypted)
    mutated[-1] ^= 0xFF
    with pytest.raises(crypto.BackupCryptoError):
        crypto.DecryptingReader(io.BytesIO(bytes(mutated)), key).read()

    with pytest.raises(crypto.BackupCryptoError, match="wrong BACKUP_ENCRYPTION_KEY"):
        crypto.DecryptingReader(io.BytesIO(encrypted[:-5]), key).read()

    aligned = _encrypted_stream(os.urandom(crypto.CHUNK_SIZE), key)
    with pytest.raises(crypto.BackupCryptoError, match="trailing"):
        crypto.DecryptingReader(io.BytesIO(aligned + b"x"), key).read()


def test_content_id_is_plain_sha256_or_keyed_hmac():
    key = bytes.fromhex("33" * 32)
    data = b"SELECT 1;\n"
    plain = crypto.content_hasher(encrypted=False, key=None)
    plain.update(data)
    encrypted = crypto.content_hasher(encrypted=True, key=key)
    encrypted.update(data)
    encrypted_same = crypto.content_hasher(encrypted=True, key=key)
    encrypted_same.update(data)
    encrypted_other = crypto.content_hasher(encrypted=True, key=bytes.fromhex("44" * 32))
    encrypted_other.update(data)

    assert plain.hexdigest() != encrypted.hexdigest()
    assert encrypted.hexdigest() == encrypted_same.hexdigest()
    assert encrypted.hexdigest() != encrypted_other.hexdigest()


def test_content_hasher_requires_key_for_encryption():
    with pytest.raises(crypto.BackupCryptoError, match="BACKUP_ENCRYPTION_KEY"):
        crypto.content_hasher(encrypted=True, key=None)


def test_parse_backup_encryption_key_is_strict():
    assert config.parse_backup_encryption_key(None) is None
    assert config.parse_backup_encryption_key("") is None
    assert config.parse_backup_encryption_key("ab" * 32) == bytes.fromhex("ab" * 32)
    for bad in ("abc", "zz" * 32, "ab" * 31, " " + "ab" * 32):
        with pytest.raises(RuntimeError, match="64 hexadecimal"):
            config.parse_backup_encryption_key(bad)


def test_gzip_over_encrypted_stream_round_trip():
    key = bytes.fromhex("55" * 32)
    content = b"-- dump\nSELECT 1;\n" * 1000
    buffer = io.BytesIO()
    with crypto.EncryptingWriter(buffer, key) as writer:
        with gzip.GzipFile(fileobj=writer, mode="wb", mtime=0) as compressed:
            compressed.write(content)
    reader = crypto.DecryptingReader(io.BytesIO(buffer.getvalue()), key)
    with gzip.GzipFile(fileobj=reader, mode="rb") as decompressed:
        assert decompressed.read() == content
