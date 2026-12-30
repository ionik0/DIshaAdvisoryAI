"""Fake AccountDirectory for tests: records which accounts were deleted; no network.

    accounts = FakeAccountDirectory()
    accounts.accounts.append(Account("user_abc", "Asha", "asha@example.com", None))
    accounts.errors.append(AccountDirectoryError("clerk 500"))  # the next call raises this
"""

from __future__ import annotations

from collections import deque

from app.core.ports import Account, AccountDirectory


class FakeAccountDirectory(AccountDirectory):
    def __init__(self) -> None:
        self.accounts: list[Account] = []  # newest first, as Clerk sorts them
        self.deleted: list[str] = []
        self.errors: deque[Exception] = deque()
        self.queries: list[tuple[str | None, int, int]] = []  # (query, limit, offset)
        self.closed = False

    async def find_accounts(self, query: str | None, limit: int, offset: int) -> list[Account]:
        if self.errors:
            raise self.errors.popleft()
        self.queries.append((query, limit, offset))
        found = [
            account for account in self.accounts
            if query is None
            or query.lower() in f"{account.user_id} {account.name} {account.email}".lower()
        ]
        return found[offset:offset + limit]

    async def get_accounts(self, user_ids: list[str]) -> list[Account]:
        if self.errors:
            raise self.errors.popleft()
        wanted = set(user_ids)
        return [account for account in self.accounts if account.user_id in wanted]

    async def delete_account(self, user_id: str) -> None:
        if self.errors:
            raise self.errors.popleft()
        self.deleted.append(user_id)

    async def close(self) -> None:
        self.closed = True
