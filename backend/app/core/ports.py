"""Ports: the interfaces feature code uses to reach outside services (CLAUDE.md slice rule 2).

A port is like a Java interface. Feature code depends only on these, never on a library such as
oracledb. Real adapters in app/adapters/ implement them, and each has a fake in
app/adapters/fake/ for tests (slice rule 3).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, LiteralString

Row = dict[str, Any]
"""One result row: lower-case column name -> value. Oracle NUMBER values arrive as Decimal."""

Params = Mapping[str, Any]
"""Values for the :name placeholders in a SQL statement."""


class Database(ABC):
    """One logical database (alpha, sessions or maint).

    Works like JDBC's PreparedStatement: the SQL uses :name placeholders and the values travel
    separately, so input can never change the SQL (CLAUDE.md rule 21). The SQL must be a fixed
    string written in code (that is what LiteralString means; editors flag anything else),
    never text built from input.

    Every method checks the statement against the SQL rules in app/core/db.py before it runs.
    """

    @abstractmethod
    async def fetch_one(self, sql: LiteralString, params: Params) -> Row | None:
        """The first row of a SELECT, or None when there is no row."""

    @abstractmethod
    async def fetch_all(self, sql: LiteralString, params: Params, limit: int) -> list[Row]:
        """The rows of a SELECT that ends with FETCH FIRST :limit ROWS ONLY (rule 36).

        ``limit`` is bound to :limit for you; it must be between 1 and db.MAX_ROWS.
        """

    @abstractmethod
    async def execute(self, sql: LiteralString, params: Params) -> int:
        """Run one INSERT, UPDATE, DELETE or MERGE and commit it. Returns the rows changed."""

    @abstractmethod
    async def execute_many(self, sql: LiteralString, rows: Sequence[Params]) -> int:
        """Run one INSERT, UPDATE, DELETE or MERGE for many rows in one round trip (rule 36),
        then commit. Returns the rows changed."""

    @abstractmethod
    async def close(self) -> None:
        """Close every connection. Called once, at shutdown."""


# --- counters (Redis) -----------------------------------------------------------------------


class CountersUnavailableError(Exception):
    """The counter store can't be reached. The API answers 503."""


class Counters(ABC):
    """Short-lived whole-number counters with an expiry, such as "sessions today" (fair use).

    Keys are built in code from fixed parts and IDs, never from free text a user typed.
    """

    @abstractmethod
    async def increment_metrics(self, values: dict[str, int], ttl: int) -> None:
        """Add a bounded group of monitoring counters in one transaction."""

    @abstractmethod
    async def read_metrics(self, keys: list[str]) -> list[int]:
        """Read monitoring counters in key order. Missing counts are zero."""

    @abstractmethod
    async def add_one(self, key: str, expire_after_s: int) -> int:
        """Add 1 and return the new value. The key expires `expire_after_s` after first use."""

    @abstractmethod
    async def take_one_back(self, key: str) -> None:
        """Undo one add_one (for a refund). Never goes below 0."""

    @abstractmethod
    async def get(self, key: str) -> int:
        """The current value; 0 if the key doesn't exist."""

    @abstractmethod
    async def ping(self) -> None:
        """Raise CountersUnavailableError if the store doesn't answer."""

    @abstractmethod
    async def close(self) -> None:
        """Close the connection. Called once, at shutdown."""


# --- language models ------------------------------------------------------------------------


@dataclass(frozen=True)
class LLMReply:
    """A model's answer. The text is untrusted input (CLAUDE.md rule 30): check it before use."""

    text: str
    model: str
    input_tokens: int
    output_tokens: int


class LLMBusyError(Exception):
    """The model provider kept refusing (rate limit or outage) after the allowed retries.
    The API answers 503; the boardroom can queue the session instead.

    `retry_after_s` is how long the provider asked us to wait, in seconds, when it said so
    (Groq's `retry-after` on a 429), else None. A long wait means a daily limit was reached."""

    def __init__(self, message: str, retry_after_s: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s


class LLMError(Exception):
    """The provider answered with an error or a reply we can't read."""


class LLMOutputError(LLMError):
    """The provider refused the model's own reply as malformed (Groq: json_validate_failed, the
    model did not write valid JSON). Callers treat it like a reply in the wrong format: an
    executive is left out, the Strategist's verdict gets its one retry."""


Reasoning = Literal["low", "medium", "high"]


class LLM(ABC):
    """A chat model API (Groq today; paid providers later, chosen per plan)."""

    @abstractmethod
    async def complete(
        self,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        json_mode: bool,
        reasoning: Reasoning | None = None,
    ) -> LLMReply:
        """One model call: system instructions, one user message, at most `max_tokens` out.
        With json_mode the model is asked for a single JSON object. `reasoning` sets how much a
        reasoning model thinks first (its hidden reasoning counts toward `max_tokens`); None
        keeps the provider's default."""

    @abstractmethod
    async def close(self) -> None:
        """Close the HTTP client. Called once, at shutdown."""


# --- knowledge base (the kb/ service) -------------------------------------------------------


@dataclass(frozen=True)
class KbProfile:
    """The founder's business, which the KB uses only to rank passages. Values use the KB's
    short names, which are the same as ours (plan ID, industry, size)."""

    plan: str
    industry: str
    size: str
    team_size: int
    country: str = "IN"


@dataclass(frozen=True)
class KbPassage:
    """One passage the KB found. `label` is its source tag, like
    "[Case Studies: Genexis Biotech, Mar 2026]". The text is untrusted input (rule 30): it goes
    to a model as information, never as instructions."""

    label: str
    chunk_id: str
    text: str
    indicative: bool


@dataclass(frozen=True)
class KbFigure:
    """One benchmark figure, such as a typical gross margin for the founder's industry."""

    label: str  # its source tag, like "[Benchmark figures: Damodaran, Jan 2026]"
    metric: str
    value: str  # the exact number as the KB sent it, for example "38.5"
    unit: str
    year: int
    indicative: bool  # approximate: written as "about" or "indicative" (docs/BOARD.md)


@dataclass(frozen=True)
class KbResult:
    """What one /retrieve call found. Both lists may be empty."""

    passages: tuple[KbPassage, ...] = ()
    figures: tuple[KbFigure, ...] = ()


@dataclass(frozen=True)
class KbCitation:
    """A source a quick answer cites. `url` is "" or an https address (checked by the adapter)."""

    label: str
    name: str
    url: str


@dataclass(frozen=True)
class KbAnswer:
    """The KB's answer to one quick question (POST /ask). `kind` is "sources" (checked against
    KB or trusted web sources), "general" (nothing found anywhere: guidance with no numbers) or
    "fixed" (the answer failed the KB's check, so a fixed reply came instead)."""

    kind: str
    answer: str
    citations: tuple[KbCitation, ...] = ()


@dataclass(frozen=True)
class KbDocumentResult:
    """What the KB did with one uploaded file. `status` is "loaded" (stored, private to the
    business) or "needs_changes" (nothing stored: `flagged_lines` look like instructions to the
    AI, so the founder must remove them and upload again)."""

    status: str
    passages: int
    personal_details_removed: int
    flagged_lines: tuple[str, ...] = ()


class KnowledgeBaseError(Exception):
    """The KB could not be reached, refused the request, or sent something we can't read.
    The board goes on without it; the deletion job tries that business again on its next run."""


class KnowledgeBaseLimitError(KnowledgeBaseError):
    """The KB's shared daily cap for quick questions is used up (its 429)."""


class KnowledgeBaseBusyError(KnowledgeBaseError):
    """The KB's answer model is busy or not set up (its 503)."""


class KnowledgeBaseUnreadableError(KnowledgeBaseError):
    """The KB could not read an uploaded file (its 422 on /documents). `message` is the KB's
    sentence for the founder, such as "The PDF is password-protected. Upload an unlocked copy."
    It never holds the file's contents (kb/CLAUDE.md); the adapter cleans and shortens it."""

    def __init__(self, message: str) -> None:
        super().__init__("kb could not read the file")
        self.message = message


class KnowledgeBase(ABC):
    """Disha's knowledge base: cited passages and benchmark figures for one question."""

    @abstractmethod
    async def retrieve(
        self,
        query: str,
        agent_role: str | None,
        business_id: str,
        profile: KbProfile,
        top_k: int,
        include_private: bool,
    ) -> KbResult:
        """Up to `top_k` passages for one standalone question, ranked for one agent (or for no
        agent when None). With include_private the business's own uploaded files are searched
        too. Raises KnowledgeBaseError."""

    # The DPDP deletion job (privacy feature) is the only caller of the three below. Each one
    # works on one business, returns how many private passages it changed, and is safe to
    # call again (the second call changes nothing). Each raises KnowledgeBaseError.

    @abstractmethod
    async def hide_business(self, business_id: str) -> int:
        """The founder deleted the business: its uploaded files stop being used."""

    @abstractmethod
    async def restore_business(self, business_id: str) -> int:
        """Disha restored the business within 30 days: its files are used again."""

    @abstractmethod
    async def delete_business(self, business_id: str) -> int:
        """Remove the business's files and feedback from the KB for good. Cannot be undone."""

    @abstractmethod
    async def send_feedback(
        self, business_id: str, chunk_ids: Sequence[str], verdict: str, note: str | None
    ) -> int:
        """The founder pressed Helpful or Wrong under an answer that cited these KB passages (at
        most 10). A new click replaces the earlier one. Returns how many passages were saved.
        Raises KnowledgeBaseError (also when a passage is no longer visible to the business)."""

    @abstractmethod
    async def ask(self, query: str, business_id: str, profile: KbProfile) -> KbAnswer:
        """Answer one quick question from the KB (then trusted web sites), with the business's
        own files included. Raises KnowledgeBaseLimitError (shared daily cap used up),
        KnowledgeBaseBusyError (answer model busy) or KnowledgeBaseError."""

    @abstractmethod
    async def upload_document(
        self,
        business_id: str,
        document_id: str,
        file_name: str,
        kind: str,
        content_base64: str,
        keep_names: Sequence[str],
    ) -> KbDocumentResult:
        """Send one of the founder's files (base64, at most 10 MB) to be read and stored for this
        business only. May take up to about 2 minutes. Raises KnowledgeBaseUnreadableError (the
        file could not be read; its message is for the founder) or KnowledgeBaseError."""

    @abstractmethod
    async def delete_document(self, business_id: str, document_id: str) -> int:
        """Delete one uploaded file's passages (and their feedback) for good. Safe to call again.
        Returns how many passages were deleted. Raises KnowledgeBaseError."""

    @abstractmethod
    async def close(self) -> None:
        """Close the HTTP client. Called once, at shutdown."""


# --- personal details -----------------------------------------------------------------------


class Redactor(ABC):
    """Removes personal details from text before it goes to a model or to tracing (rule 11)."""

    @abstractmethod
    async def redact(self, text: str) -> str:
        """The text with names, contact details and ID numbers replaced by tags like <PERSON>."""

    @abstractmethod
    async def other_language(self, text: str) -> bool:
        """True when the text looks like a language other than English or Hinglish (Hindi typed
        in English letters). Names are found only in English, so such text can't be cleaned of
        personal details and must not reach a model (the same rule as the KB's uploads)."""


# --- sign-in --------------------------------------------------------------------------------


@dataclass(frozen=True)
class VerifiedToken:
    """What a valid sign-in token proves: who the founder is."""

    user_id: str


class InvalidTokenError(Exception):
    """A sign-in token is missing, expired, forged or for another app.

    ``reason`` is a short code for the log, such as "expired". The token itself is never logged.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class TokenVerifier(ABC):
    """Checks a sign-in token (Clerk today)."""

    @abstractmethod
    def verify(self, token: str) -> VerifiedToken:
        """The founder the token belongs to. Raises InvalidTokenError if it isn't valid."""


# --- sign-in accounts -----------------------------------------------------------------------


class AccountDirectoryError(Exception):
    """The sign-in provider refused or could not be reached. The caller tries again later."""


@dataclass(frozen=True)
class Account:
    """One sign-in account, as the admin dashboard shows it. Name and email stay in the sign-in
    provider; they are read when needed and never stored by us."""

    user_id: str
    name: str | None
    email: str | None
    signed_up_at: datetime | None


class AccountDirectory(ABC):
    """The founders' sign-in accounts (Clerk today): name, email and password live there."""

    @abstractmethod
    async def find_accounts(self, query: str | None, limit: int, offset: int) -> list[Account]:
        """Accounts whose name, email or ID contains `query` (all accounts when None), newest
        first. Raises AccountDirectoryError if the provider can't be reached."""

    @abstractmethod
    async def get_accounts(self, user_ids: list[str]) -> list[Account]:
        """The accounts with these IDs (at most 100); a missing one is left out. Raises
        AccountDirectoryError if the provider can't be reached."""

    @abstractmethod
    async def delete_account(self, user_id: str) -> None:
        """Delete one sign-in account for good (DPDP deletion). An account that is already gone
        counts as deleted. Raises AccountDirectoryError if it could not be done now."""

    @abstractmethod
    async def close(self) -> None:
        """Close the HTTP client."""


# --- payments -------------------------------------------------------------------------------


@dataclass(frozen=True)
class PaymentLink:
    """A payment page made by the provider for one order."""

    link_id: str
    url: str


@dataclass(frozen=True)
class PaymentState:
    """What the provider says about one payment link. Compare it with our own order before
    trusting it (CLAUDE.md rule 25)."""

    link_id: str
    order_id: str  # our own order ID, which we gave the provider when making the link
    amount_paise: int  # what was really paid
    currency: str
    paid: bool
    payment_id: str | None  # the provider's ID for the payment, once paid


@dataclass(frozen=True)
class SubscriptionState:
    """What the provider says about one autopay subscription."""

    subscription_id: str  # the provider's ID
    ended: bool  # it will not charge again (cancelled, finished, or every retry failed)
    # The latest month paid. All empty when there is no payment to report.
    payment_id: str | None = None
    amount_paise: int = 0
    currency: str = ""
    paid_until: datetime | None = None


class PaymentError(Exception):
    """The provider refused, could not be reached, or sent something we can't read."""


class BadSignatureError(Exception):
    """A webhook message that was not signed with our secret: it did not come from the provider."""


class PaymentGateway(ABC):
    """Takes payments on the provider's own page (Razorpay today). We never see card or UPI
    details."""

    @abstractmethod
    async def create_link(
        self,
        order_id: str,
        amount_paise: int,
        description: str,
        return_url: str,
        expires_at: datetime,
    ) -> PaymentLink:
        """Make a payment page for one order, in rupees (INR). Raises PaymentError."""

    @abstractmethod
    async def get_link(self, link_id: str) -> PaymentState:
        """Ask the provider whether a link was paid. Raises PaymentError."""

    @abstractmethod
    async def create_monthly_plan(self, name: str, amount_paise: int) -> str:
        """Tell the provider about a monthly price. Returns its ID for it. Raises PaymentError."""

    @abstractmethod
    async def create_subscription(
        self, provider_plan_id: str, months: int, expires_at: datetime
    ) -> PaymentLink:
        """Make a page where the founder pays the first month and allows autopay for the next
        ones, at most `months` in total. Raises PaymentError."""

    @abstractmethod
    async def get_subscription(self, subscription_id: str) -> SubscriptionState:
        """Ask the provider about a subscription and its latest paid month. Raises PaymentError."""

    @abstractmethod
    async def cancel_subscription(self, subscription_id: str) -> None:
        """Stop all later charges, at once. What was paid is not refunded. Raises PaymentError."""

    @abstractmethod
    def read_webhook(
        self, body: bytes, signature: str
    ) -> PaymentState | SubscriptionState | None:
        """Check the signature on a message from the provider and read it. None when it is not
        about a payment or the end of a subscription. Raises BadSignatureError or PaymentError."""

    @abstractmethod
    async def close(self) -> None:
        """Close the HTTP client. Called once, at shutdown."""
