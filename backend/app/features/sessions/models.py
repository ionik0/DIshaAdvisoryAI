"""Models for the sessions feature. A session is one chat with the board."""

from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.core.models import InputModel

# Longest founder question (the user's choice: about 500 tokens of the 8,000 per call).
MAX_QUESTION_CHARS = 2000
# Longest board answer: the verdict shown to the founder is up to 6 KB (docs/BOARD.md).
MAX_ANSWER_CHARS = 6000

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def _no_control_chars(value: str) -> str:
    if _CONTROL_CHARS.search(value):
        raise ValueError("must not contain control characters")
    return value


SessionTitle = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=80),
    AfterValidator(_no_control_chars),
]


class Role(StrEnum):
    """Who wrote a message: the founder, or the board (the Strategist's consolidated answer)."""

    FOUNDER = "founder"
    BOARD = "board"


class SessionInput(InputModel):
    """Start a session. The title is optional."""

    title: SessionTitle = "New session"


class SessionOut(BaseModel):
    """One session, as the API returns it."""

    chat_id: str
    business_id: str
    title: str
    created_at: datetime
    last_active_at: datetime


class MessageOut(BaseModel):
    """One message. ``seq`` counts 1, 2, 3... within the session."""

    message_id: str
    seq: int
    role: Role
    content: str
    created_at: datetime


class SessionWithMessages(BaseModel):
    """GET /api/sessions/{chat_id}: the session and one page of messages, oldest first."""

    session: SessionOut
    messages: list[MessageOut]


class BranchCopy(BaseModel):
    """Messages copied into a new session that has no Alpha row yet (internal: the verdicts
    feature makes branches). `message_ids` maps each copied message's old ID to its new one."""

    model_config = ConfigDict(frozen=True)

    chat_id: str
    messages_db: str
    message_ids: dict[str, str]


class ChatRef(BaseModel):
    """A session the signed-in founder owns, and where its messages are. Internal: the
    boardroom gets one from get_chat() and passes it back to add_message()."""

    model_config = ConfigDict(frozen=True)

    chat_id: str
    business_id: str
    user_id: str
    messages_db: str
    session: SessionOut
