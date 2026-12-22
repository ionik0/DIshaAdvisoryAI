"""In-memory BackupStore for tests: keeps each uploaded file's bytes by name."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.core.ports import BackupStore


class FakeBackupStore(BackupStore):
    def __init__(self, fail: Exception | None = None) -> None:
        self.stored: dict[str, bytes] = {}
        self._fail = fail

    async def put(self, name: str, path: Path) -> None:
        if self._fail is not None:
            raise self._fail
        self.stored[name] = await asyncio.to_thread(path.read_bytes)
