"""Encrypted backup files (AES-256-GCM in frames), so a large backup never sits in memory.

File layout: MAGIC, a random 16-byte file ID, then frames. Each frame is its length (4 bytes),
a random 12-byte nonce and the encrypted bytes with their 16-byte tag. Each frame is tied to
the file ID, its place in the file and whether it is the last one, so a frame that is
changed, moved, copied from another backup, or a file that was cut short, is refused.
"""

from __future__ import annotations

import base64
import binascii
import os
import struct
from collections.abc import Iterator
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"DKB1"
FRAME = 1024 * 1024  # plain bytes per frame
_TAG = 16
_NONCE = 12
_ID = 16


class SealError(Exception):
    """Wrong key, or a damaged or incomplete file. Never says which byte or holds data."""


def new_key() -> str:
    """32 random bytes as base64: the value for KB_BACKUP_KEY."""
    return base64.b64encode(os.urandom(32)).decode()


def read_key(value: str) -> bytes:
    try:
        key = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise SealError("KB_BACKUP_KEY is not valid base64.") from None
    if len(key) != 32:
        raise SealError("KB_BACKUP_KEY must be 32 bytes (make one with kb_backup.py new-key).")
    return key


def _extra(file_id: bytes, index: int, last: bool) -> bytes:
    return MAGIC + file_id + struct.pack(">Q?", index, last)


class Sealer:
    """Encrypts what is written to it into `out`. Call close() once at the end."""

    def __init__(self, key: bytes, out: BinaryIO) -> None:
        self._aead = AESGCM(key)
        self._out = out
        self._id = os.urandom(_ID)
        self._index = 0
        self._buffer = bytearray()
        out.write(MAGIC + self._id)

    def write(self, data: bytes) -> None:
        self._buffer += data
        while len(self._buffer) > FRAME:  # more follows, so this frame is not the last
            self._frame(bytes(self._buffer[:FRAME]), last=False)
            del self._buffer[:FRAME]

    def close(self) -> None:
        self._frame(bytes(self._buffer), last=True)
        self._buffer.clear()

    def _frame(self, plain: bytes, last: bool) -> None:
        nonce = os.urandom(_NONCE)
        sealed = self._aead.encrypt(nonce, plain, _extra(self._id, self._index, last))
        self._out.write(struct.pack(">I", len(sealed)) + nonce + sealed)
        self._index += 1


def unseal(key: bytes, source: BinaryIO) -> Iterator[bytes]:
    """The plain bytes, frame by frame. Raises SealError for a wrong key or a bad file."""
    aead = AESGCM(key)
    head = source.read(len(MAGIC) + _ID)
    if len(head) != len(MAGIC) + _ID or not head.startswith(MAGIC):
        raise SealError("This is not a KB backup file.")
    file_id = head[len(MAGIC):]
    index = 0
    while True:
        size_bytes = source.read(4)
        if len(size_bytes) != 4:
            raise SealError("The backup file is cut short.")
        (size,) = struct.unpack(">I", size_bytes)
        if not _TAG <= size <= FRAME + _TAG:
            raise SealError("The backup file is damaged.")
        nonce = source.read(_NONCE)
        sealed = source.read(size)
        if len(nonce) != _NONCE or len(sealed) != size:
            raise SealError("The backup file is cut short.")
        for last in (False, True):
            try:
                plain = aead.decrypt(nonce, sealed, _extra(file_id, index, last))
                break
            except InvalidTag:
                continue
        else:
            raise SealError("Wrong KB_BACKUP_KEY, or the backup file was changed.")
        yield plain
        index += 1
        if last:
            if source.read(1):
                raise SealError("The backup file has extra bytes after its end.")
            return
