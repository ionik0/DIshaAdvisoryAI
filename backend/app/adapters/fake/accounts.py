"""Fake AccountDirectory for tests: records which accounts were deleted; no network.

    accounts = FakeAccountDirectory()
    accounts.errors.append(AccountDirectoryError("clerk 500"))  # the next call raises this
"""

from __future__ import annotations

from collections import deque

from app.core.ports import AccountDirectory


class FakeAccountDirectory(AccountDirectory):
    def __init__(self) -> None:
        self.deleted: list[str] = []
        self.errors: deque[Exception] = deque()
        self.closed = False

    async def delete_account(self, user_id: str) -> None:
        if self.errors:
            raise self.errors.popleft()
        self.deleted.append(user_id)

    async def close(self) -> None:
        self.closed = True
