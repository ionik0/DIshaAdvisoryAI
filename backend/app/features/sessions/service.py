"""The sessions feature's public entry point (other features call only this file).

Routing (docs/DATA_MODEL.md): a session's row in Alpha says which sessions DB holds its messages.
It is fixed when the session starts and never changes (CLAUDE.md rule 15). Today there is one.
The boardroom (feature 9) uses get_chat() and add_message(); founders read through the routes.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.core.db import Databases, DbName
from app.core.ports import Row
from app.core.security import ApiError
from app.features.businesses import service as businesses
from app.features.sessions import repository
from app.features.sessions.models import (
    MAX_ANSWER_CHARS,
    MAX_QUESTION_CHARS,
    BranchCopy,
    ChatRef,
    MessageOut,
    Role,
    SessionInput,
    SessionOut,
    SessionWithMessages,
)
from app.features.users.service import CurrentUser

__all__ = [
    "MAX_BRANCH_MESSAGES",
    "MAX_QUESTION_CHARS",
    "SESSIONS_DBS",
    "BranchCopy",
    "ChatRef",
    "MessageOut",
    "Role",
    "SessionInput",
    "SessionOut",
    "SessionWithMessages",
    "add_branch",
    "add_message",
    "check_room",
    "copy_for_branch",
    "get_chat",
    "list_for_business",
    "message_seq",
    "read",
    "recent_messages",
    "start",
]

# New sessions go here. More sessions DBs can be added later (docs/DATA_MODEL.md, "Routing").
NEW_SESSIONS_DB: DbName = "sessions"
SESSIONS_DBS: frozenset[DbName] = frozenset({"sessions"})  # every sessions DB that exists
_MAX_CHARS = {Role.FOUNDER: MAX_QUESTION_CHARS, Role.BOARD: MAX_ANSWER_CHARS}
# A branch copies at most this many messages: the last ones up to the chosen answer. The board
# reads only the last few, and a session rarely has this many.
MAX_BRANCH_MESSAGES = 100
MAX_TITLE_CHARS = 80
# Higher than any message's place in a session, so "before it" means every message.
_AFTER_EVERY_MESSAGE = 10**9


async def start(
    databases: Databases,
    user: CurrentUser,
    business_id: str,
    data: SessionInput,
    max_per_business: int,
) -> SessionOut:
    """Start a session for one of the founder's businesses, in the sessions DB."""
    await businesses.get(databases, user, business_id)  # 404 if not theirs
    await check_room(databases, user, business_id, max_per_business)
    alpha = databases.get("alpha")

    chat_id = uuid.uuid4().hex
    created_at = datetime.now(UTC)
    row = repository.new_chat_row(
        chat_id, business_id, user.user_id, NEW_SESSIONS_DB, data.title, created_at
    )
    await repository.add_chat(alpha, row)
    return SessionOut(
        chat_id=chat_id,
        business_id=business_id,
        title=data.title,
        created_at=created_at,
        last_active_at=created_at,
    )


async def check_room(
    databases: Databases, user: CurrentUser, business_id: str, max_per_business: int
) -> None:
    """409 when the business already has the most sessions allowed (a branch counts too)."""
    alpha = databases.get("alpha")
    if await repository.count_for_business(alpha, user.user_id, business_id) >= max_per_business:
        raise ApiError(409, "session_limit", "This business has reached the most sessions allowed.")


async def list_for_business(
    databases: Databases, user: CurrentUser, business_id: str, limit: int
) -> list[SessionOut]:
    """The business's sessions, most recently active first. 404 if the business isn't theirs."""
    await businesses.get(databases, user, business_id)
    rows = await repository.list_for_business(
        databases.get("alpha"), user.user_id, business_id, limit
    )
    return [_session(row) for row in rows]


async def get_chat(databases: Databases, user: CurrentUser, chat_id: str) -> ChatRef:
    """A session the founder owns, and where its messages are. 404 if it isn't theirs, is missing,
    or it or its business was deleted."""
    row = await repository.get_chat(databases.get("alpha"), user.user_id, chat_id)
    if row is None:
        raise ApiError(404, "not_found", "Session not found.")
    messages_db = row["messages_db"]
    if messages_db not in SESSIONS_DBS:  # the DB constraint already ensures this; check anyway
        raise RuntimeError("A chat points at a database that is not a sessions database.")
    return ChatRef(
        chat_id=row["chat_id"],
        business_id=row["business_id"],
        user_id=user.user_id,
        messages_db=messages_db,
        session=_session(row),
    )


async def read(
    databases: Databases, user: CurrentUser, chat_id: str, before_seq: int, limit: int
) -> SessionWithMessages:
    """The session and up to `limit` messages before `before_seq`, oldest first."""
    chat = await get_chat(databases, user, chat_id)
    rows = await repository.page_of_messages(
        databases.get(chat.messages_db), chat.chat_id, chat.business_id, before_seq, limit
    )
    messages = [_message(row) for row in reversed(rows)]
    return SessionWithMessages(session=chat.session, messages=messages)


async def recent_messages(databases: Databases, chat: ChatRef, limit: int) -> list[MessageOut]:
    """The last `limit` messages of a chat the founder owns (from get_chat), oldest first."""
    rows = await repository.page_of_messages(
        databases.get(chat.messages_db), chat.chat_id, chat.business_id, _AFTER_EVERY_MESSAGE, limit
    )
    return [_message(row) for row in reversed(rows)]


async def add_message(databases: Databases, chat: ChatRef, role: Role, content: str) -> MessageOut:
    """Store one message at the end of the session and mark the session active.

    The text must be non-empty and within the limit for its role (2,000 characters for a
    question, 6,000 for a board answer). Raises ValueError otherwise: callers check first.
    """
    if not content.strip() or len(content) > _MAX_CHARS[role]:
        raise ValueError(f"A {role.value} message must be 1 to {_MAX_CHARS[role]} characters.")
    messages = databases.get(chat.messages_db)
    message_id = uuid.uuid4().hex
    await repository.add_message(
        messages,
        {
            "message_id": message_id,
            "chat_id": chat.chat_id,
            "business_id": chat.business_id,
            "role": role.value,
            "content": content,
        },
    )
    row = await repository.get_message(messages, chat.business_id, message_id)
    if row is None:
        raise RuntimeError("The message is missing right after it was added.")
    await repository.touch_chat(databases.get("alpha"), chat.user_id, chat.chat_id)
    return _message(row)


async def message_seq(databases: Databases, chat: ChatRef, message_id: str) -> int | None:
    """The number of one message of this chat, or None if the chat has no such message."""
    row = await repository.get_message(databases.get(chat.messages_db), chat.business_id,
                                       message_id)
    return None if row is None else int(row["seq"])


async def copy_for_branch(databases: Databases, chat: ChatRef, up_to_seq: int) -> BranchCopy:
    """Copy the chat's messages up to and including number `up_to_seq` (the last
    MAX_BRANCH_MESSAGES of them) into a new session's messages. The new session has no Alpha row
    yet, so the founder can't see it until add_branch(): a copy that fails half way is never
    shown. Rows are keyed by the same business, like every message (rule 9)."""
    source = databases.get(chat.messages_db)
    rows = await repository.page_of_messages(
        source, chat.chat_id, chat.business_id, up_to_seq + 1, MAX_BRANCH_MESSAGES
    )
    rows.reverse()  # oldest first
    new_chat_id = uuid.uuid4().hex
    message_ids: dict[str, str] = {}
    copies = []
    for number, row in enumerate(rows, start=1):
        new_id = uuid.uuid4().hex
        message_ids[row["message_id"]] = new_id
        copies.append({
            "message_id": new_id,
            "chat_id": new_chat_id,
            "business_id": chat.business_id,
            "seq": number,
            "role": row["role"],
            "content": row["content"],
            "created_at": row["created_at"],
        })
    if copies:
        await repository.add_copies(databases.get(NEW_SESSIONS_DB), copies)
    return BranchCopy(chat_id=new_chat_id, messages_db=NEW_SESSIONS_DB, message_ids=message_ids)


async def add_branch(
    databases: Databases, user: CurrentUser, chat: ChatRef, copy: BranchCopy
) -> SessionOut:
    """The Alpha row of a branch, written last, after its messages and verdicts were copied."""
    title = f"Branch of {chat.session.title}"[:MAX_TITLE_CHARS].strip()
    created_at = datetime.now(UTC)
    row = repository.new_chat_row(
        copy.chat_id, chat.business_id, user.user_id, copy.messages_db, title, created_at
    )
    await repository.add_chat(databases.get("alpha"), row)
    return SessionOut(chat_id=copy.chat_id, business_id=chat.business_id, title=title,
                      created_at=created_at, last_active_at=created_at)


def _session(row: Row) -> SessionOut:
    return SessionOut(
        chat_id=row["chat_id"],
        business_id=row["business_id"],
        title=row["title"],
        created_at=row["created_at"],
        last_active_at=row["last_active_at"],
    )


def _message(row: Row) -> MessageOut:
    return MessageOut(
        message_id=row["message_id"],
        seq=int(row["seq"]),
        role=row["role"],
        content=row["content"],
        created_at=row["created_at"],
    )
