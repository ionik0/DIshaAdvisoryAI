"""DB access for sessions: the chat index in Alpha, and messages in the chat's sessions DB.

Alpha queries filter by the owner's user_id and skip deleted chats and businesses. Sessions-DB
queries filter by chat_id and business_id (CLAUDE.md rule 9).
"""

from __future__ import annotations

from datetime import datetime
from typing import LiteralString

from app.core.ports import Database, Row

# --- Alpha ------------------------------------------------------------------------------------

_COUNT_FOR_BUSINESS: LiteralString = (
    "SELECT COUNT(*) AS n FROM chats WHERE business_id = :business_id AND user_id = :user_id "
    "AND deleted_at IS NULL"
)

_INSERT_CHAT: LiteralString = (
    "INSERT INTO chats (chat_id, business_id, user_id, messages_db, title, created_at, "
    "last_active_at) VALUES (:chat_id, :business_id, :user_id, :messages_db, :title, "
    ":created_at, :created_at)"
)

_LIST_FOR_BUSINESS: LiteralString = (
    "SELECT chat_id, business_id, title, created_at, last_active_at FROM chats "
    "WHERE business_id = :business_id AND user_id = :user_id AND deleted_at IS NULL "
    "ORDER BY last_active_at DESC FETCH FIRST :limit ROWS ONLY"
)

# The chat must be the founder's, and neither it nor its business may be deleted.
_GET_CHAT: LiteralString = (
    "SELECT c.chat_id, c.business_id, c.messages_db, c.title, c.created_at, c.last_active_at "
    "FROM chats c JOIN businesses b ON b.business_id = c.business_id "
    "WHERE c.chat_id = :chat_id AND c.user_id = :user_id "
    "AND c.deleted_at IS NULL AND b.deleted_at IS NULL"
)

_TOUCH_CHAT: LiteralString = (
    "UPDATE chats SET last_active_at = SYSTIMESTAMP "
    "WHERE chat_id = :chat_id AND user_id = :user_id"
)


async def count_for_business(alpha: Database, user_id: str, business_id: str) -> int:
    row = await alpha.fetch_one(
        _COUNT_FOR_BUSINESS, {"business_id": business_id, "user_id": user_id}
    )
    return int(row["n"]) if row else 0


async def add_chat(alpha: Database, row: dict[str, object]) -> None:
    await alpha.execute(_INSERT_CHAT, row)


async def list_for_business(
    alpha: Database, user_id: str, business_id: str, limit: int
) -> list[Row]:
    params = {"business_id": business_id, "user_id": user_id}
    return await alpha.fetch_all(_LIST_FOR_BUSINESS, params, limit=limit)


async def get_chat(alpha: Database, user_id: str, chat_id: str) -> Row | None:
    return await alpha.fetch_one(_GET_CHAT, {"chat_id": chat_id, "user_id": user_id})


async def touch_chat(alpha: Database, user_id: str, chat_id: str) -> None:
    await alpha.execute(_TOUCH_CHAT, {"chat_id": chat_id, "user_id": user_id})


# --- sessions DB ------------------------------------------------------------------------------

# The next number is worked out inside the INSERT, in one round trip. If two messages race,
# the unique (chat_id, seq) constraint stops the second one instead of storing a duplicate.
_INSERT_MESSAGE: LiteralString = (
    "INSERT INTO messages (message_id, chat_id, business_id, seq, role, content) "
    "SELECT :message_id, :chat_id, :business_id, NVL(MAX(seq), 0) + 1, :role, :content "
    "FROM messages WHERE chat_id = :chat_id AND business_id = :business_id"
)

_GET_MESSAGE: LiteralString = (
    "SELECT message_id, seq, role, content, created_at FROM messages "
    "WHERE message_id = :message_id AND business_id = :business_id"
)

# Newest first, so the page before `before_seq` is found with the (chat_id, seq) index.
_PAGE: LiteralString = (
    "SELECT message_id, seq, role, content, created_at FROM messages "
    "WHERE chat_id = :chat_id AND business_id = :business_id AND seq < :before_seq "
    "ORDER BY seq DESC FETCH FIRST :limit ROWS ONLY"
)


# A branch's copies keep their order and times; their numbers start again at 1 (rule 36: one
# round trip for all of them).
_INSERT_COPY: LiteralString = (
    "INSERT INTO messages (message_id, chat_id, business_id, seq, role, content, created_at) "
    "VALUES (:message_id, :chat_id, :business_id, :seq, :role, :content, :created_at)"
)


async def add_copies(messages: Database, rows: list[dict[str, object]]) -> None:
    await messages.execute_many(_INSERT_COPY, rows)


async def add_message(messages: Database, row: dict[str, object]) -> None:
    await messages.execute(_INSERT_MESSAGE, row)


async def get_message(messages: Database, business_id: str, message_id: str) -> Row | None:
    params = {"message_id": message_id, "business_id": business_id}
    return await messages.fetch_one(_GET_MESSAGE, params)


async def page_of_messages(
    messages: Database, chat_id: str, business_id: str, before_seq: int, limit: int
) -> list[Row]:
    params = {"chat_id": chat_id, "business_id": business_id, "before_seq": before_seq}
    return await messages.fetch_all(_PAGE, params, limit=limit)


def new_chat_row(
    chat_id: str, business_id: str, user_id: str, messages_db: str, title: str, created_at: datetime
) -> dict[str, object]:
    return {
        "chat_id": chat_id,
        "business_id": business_id,
        "user_id": user_id,
        "messages_db": messages_db,
        "title": title,
        "created_at": created_at,
    }
