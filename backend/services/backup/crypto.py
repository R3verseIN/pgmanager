from __future__ import annotations

import hashlib
import hmac
from typing import BinaryIO, Protocol

from nacl import bindings

CHUNK_SIZE = 1024 * 1024

_KEYBYTES = bindings.crypto_secretstream_xchacha20poly1305_KEYBYTES
_HEADERBYTES = bindings.crypto_secretstream_xchacha20poly1305_HEADERBYTES
_ABYTES = bindings.crypto_secretstream_xchacha20poly1305_ABYTES
_TAG_MESSAGE = bindings.crypto_secretstream_xchacha20poly1305_TAG_MESSAGE
_TAG_FINAL = bindings.crypto_secretstream_xchacha20poly1305_TAG_FINAL
_STATE = bindings.crypto_secretstream_xchacha20poly1305_state

_ENCRYPTION_KEY_LABEL = b"pgmanager backup encryption v1"
_CONTENT_ID_KEY_LABEL = b"pgmanager backup content id v1"
_DECRYPT_ERROR = "wrong BACKUP_ENCRYPTION_KEY or corrupted backup"


class BackupCryptoError(RuntimeError):
    pass


class ContentHasher(Protocol):
    def update(self, data: bytes) -> None: ...

    def hexdigest(self) -> str: ...


def _subkey(root_key: bytes, label: bytes) -> bytes:
    if len(root_key) != _KEYBYTES:
        raise BackupCryptoError(
            f"Backup encryption key must be {_KEYBYTES} bytes"
        )
    return hmac.new(root_key, label, hashlib.sha256).digest()


def content_hasher(*, encrypted: bool, key: bytes | None) -> ContentHasher:
    if not encrypted:
        return hashlib.sha256()
    if key is None:
        raise BackupCryptoError(
            "Encrypted backups require BACKUP_ENCRYPTION_KEY"
        )
    return hmac.new(
        _subkey(key, _CONTENT_ID_KEY_LABEL),
        digestmod=hashlib.sha256,
    )


class EncryptingWriter:
    """Buffered plaintext-to-secretstream writer with fixed-size chunks."""

    def __init__(self, destination: BinaryIO, root_key: bytes) -> None:
        self._destination = destination
        self._state = _STATE()
        self._buffer = bytearray()
        self._closed = False
        header = bindings.crypto_secretstream_xchacha20poly1305_init_push(
            self._state, _subkey(root_key, _ENCRYPTION_KEY_LABEL)
        )
        self._write_all(header)

    def _write_all(self, data: bytes) -> None:
        written = self._destination.write(data)
        if written != len(data):
            raise BackupCryptoError(
                f"Short write while encrypting backup: wrote {written} of "
                f"{len(data)} bytes"
            )

    def _push(self, chunk: bytes, tag: int) -> None:
        ciphertext = bindings.crypto_secretstream_xchacha20poly1305_push(
            self._state, chunk, tag=tag
        )
        self._write_all(ciphertext)

    def write(self, data: bytes) -> int:
        if self._closed:
            raise BackupCryptoError("Cannot write to a closed encrypted stream")
        self._buffer.extend(data)
        while len(self._buffer) > CHUNK_SIZE:
            chunk = bytes(self._buffer[:CHUNK_SIZE])
            del self._buffer[:CHUNK_SIZE]
            self._push(chunk, _TAG_MESSAGE)
        return len(data)

    def finish(self) -> None:
        if self._closed:
            return
        self._push(bytes(self._buffer), _TAG_FINAL)
        self._buffer.clear()
        self._closed = True

    def __enter__(self) -> EncryptingWriter:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is None:
            self.finish()
        else:
            self._closed = True


class DecryptingReader:
    """Incremental secretstream reader that rejects corruption and truncation."""

    def __init__(self, source: BinaryIO, root_key: bytes) -> None:
        self._source = source
        self._state = _STATE()
        self._plain = b""
        self._offset = 0
        self._ended = False
        header = self._read_exact(_HEADERBYTES)
        if len(header) != _HEADERBYTES:
            raise BackupCryptoError(
                f"Cannot decrypt backup: {_DECRYPT_ERROR}"
            )
        try:
            bindings.crypto_secretstream_xchacha20poly1305_init_pull(
                self._state, header, _subkey(root_key, _ENCRYPTION_KEY_LABEL)
            )
        except Exception as cause:
            raise BackupCryptoError(
                f"Cannot decrypt backup: {_DECRYPT_ERROR}"
            ) from cause

    def _read_exact(self, size: int) -> bytes:
        chunks: list[bytes] = []
        total = 0
        while total < size:
            chunk = self._source.read(size - total)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        return b"".join(chunks)

    def _next_chunk(self) -> bool:
        if self._ended:
            return False
        ciphertext = self._read_exact(CHUNK_SIZE + _ABYTES)
        if not ciphertext:
            raise BackupCryptoError(
                f"Cannot decrypt backup: {_DECRYPT_ERROR} (truncated stream)"
            )
        try:
            plaintext, tag = bindings.crypto_secretstream_xchacha20poly1305_pull(
                self._state, ciphertext
            )
        except Exception as cause:
            raise BackupCryptoError(
                f"Cannot decrypt backup: {_DECRYPT_ERROR}"
            ) from cause
        if tag == _TAG_FINAL:
            self._ended = True
            if self._source.read(1):
                raise BackupCryptoError(
                    f"Cannot decrypt backup: {_DECRYPT_ERROR} "
                    "(trailing data after final chunk)"
                )
        elif tag != _TAG_MESSAGE:
            raise BackupCryptoError(
                f"Cannot decrypt backup: {_DECRYPT_ERROR} "
                "(unexpected stream tag)"
            )
        self._plain = plaintext
        self._offset = 0
        return True

    def read(self, size: int = -1) -> bytes:
        if size == 0:
            return b""
        if size is None or size < 0:
            output = bytearray()
            while True:
                chunk = self.read(CHUNK_SIZE)
                if not chunk:
                    return bytes(output)
                output.extend(chunk)
        output = bytearray()
        while len(output) < size:
            if self._offset >= len(self._plain):
                if not self._next_chunk():
                    break
            take = min(size - len(output), len(self._plain) - self._offset)
            output.extend(self._plain[self._offset : self._offset + take])
            self._offset += take
        return bytes(output)
