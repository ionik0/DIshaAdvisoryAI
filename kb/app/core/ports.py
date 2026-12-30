"""Ports: interfaces feature code uses to reach outside services (like Java interfaces).

Feature code depends only on these, never on oracledb. Adapters in app/adapters/ implement
them; each has a fake in app/adapters/fake/ for tests.
"""

from __future__ import annotations

import datetime as dt
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, LiteralString

Row = dict[str, Any]
"""One result row: lower-case column name -> value."""

Params = Mapping[str, Any]
"""Values for the :name bind variables of a statement."""

Step = tuple[LiteralString, Sequence[Params]]
"""One statement and the rows to run it for, inside an all-or-nothing batch."""


class ReadDatabase(ABC):
    """Read-only access, used by /retrieve and /ask (signed in as the KB_READ user).

    SQL is a fixed string in code (LiteralString) with :name bind variables; values travel
    separately, so input can never change the SQL. Statements are checked by app/core/db.py.

    `business_id` names the business a statement works for. The database's privacy lock (VPD,
    migration 0002) then shows and changes only that business's private rows plus shared rows;
    with no business_id, only shared rows. It is a second layer: queries still filter by
    business_id in SQL (K3).
    """

    @abstractmethod
    async def fetch_one(self, sql: LiteralString, params: Params,
                        business_id: str | None = None) -> Row | None:
        """The first row of a SELECT, or None."""

    @abstractmethod
    async def fetch_all(self, sql: LiteralString, params: Params, limit: int,
                        business_id: str | None = None) -> list[Row]:
        """Rows of a SELECT ending with FETCH FIRST :limit ROWS ONLY; :limit is bound for you."""

    @abstractmethod
    async def close(self) -> None:
        """Close every connection. Called once, at shutdown."""


class WriteDatabase(ReadDatabase):
    """Read and write access (signed in as the KB_WRITE user): ingestion, founder uploads and
    the privacy endpoints the backend's deletion job calls."""

    @abstractmethod
    async def execute(self, sql: LiteralString, params: Params,
                      business_id: str | None = None) -> int:
        """Run one INSERT, UPDATE, DELETE or MERGE and commit. Returns rows changed."""

    @abstractmethod
    async def execute_many(self, sql: LiteralString, rows: Sequence[Params],
                           business_id: str | None = None) -> int:
        """Run one statement for many rows in one round trip, then commit."""

    @abstractmethod
    async def execute_batch(self, steps: Sequence[Step],
                            business_id: str | None = None) -> list[int]:
        """Run every step in ONE transaction: all rows are saved, or none are (K12).
        Returns the rows changed by each step."""


EMBEDDING_DIMS = 1024
"""bge-m3 vector size; the kb_chunks.embedding column has the same size."""


class Embedder(ABC):
    """Turns texts into vectors (bge-m3, int8 ONNX)."""

    version: str
    """Which model file makes the vectors. Stored with each passage (kb_chunks.embed_model), because
    vectors from different models can't be compared."""

    @abstractmethod
    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One EMBEDDING_DIMS-long, normalised vector per text, in the same order."""


class Reranker(ABC):
    """Scores how well each passage answers a query (bge-reranker-v2-m3, int8 ONNX)."""

    @abstractmethod
    async def score(self, query: str, texts: Sequence[str]) -> list[float]:
        """One score from 0 to 1 per text, in the same order; higher is more relevant."""


@dataclass(frozen=True)
class WebResult:
    """One search hit as the provider returned it. Untrusted until checked."""

    url: str
    title: str
    content: str
    published: dt.date | None = None


class WebSearchError(Exception):
    """The search provider did not answer usefully. Callers carry on without web results."""


class WebSearch(ABC):
    """Searches the web on a fixed list of sites (Tavily). Raises WebSearchError on failure."""

    @abstractmethod
    async def search(self, query: str, domains: Sequence[str], max_results: int) -> list[WebResult]:
        """Up to max_results hits from the given domains only."""

    @abstractmethod
    async def close(self) -> None:
        """Close the HTTP client. Called once, at shutdown."""


@dataclass(frozen=True)
class Observation:
    """The latest value of one data series as the provider published it; untrusted until checked."""

    year: int
    value: Decimal
    published_on: dt.date
    doubt: str | None = None  # why the provider's own data contradicts this value


class SeriesError(Exception):
    """The data provider did not answer usefully. The load stops; nothing is saved."""


class SeriesSource(ABC):
    """An official statistics API (World Bank, data.gov.in, ...). Raises SeriesError on failure."""

    @abstractmethod
    async def latest(
        self, series: str, geography: str, row: str | None = None,
    ) -> Observation | None:
        """The most recent non-empty value of a series for an ISO country code or GLOBAL;
        None when the provider has no value. row ("field=value") picks one line of a table,
        for sources whose series is a table (data.gov.in); others refuse it."""

    @abstractmethod
    async def close(self) -> None:
        """Close the HTTP client."""


# --- Founder documents (Slice 5a) ---

class DocumentError(ValueError):
    """The file can't be read: wrong type, damaged, locked, too long or no text. The message is
    safe to show the founder; it never holds the file's contents."""


class DocumentReader(ABC):
    """Plain text from a founder's file (PDF, DOCX, TXT, CSV)."""

    @abstractmethod
    def read(self, kind: str, data: bytes) -> str:
        """The file's visible text. Raises DocumentError. Blocking: call it in a thread."""


@dataclass(frozen=True)
class Redacted:
    text: str
    removed: int  # how many personal details were replaced


class PiiRedactor(ABC):
    """Replaces personal details (names, phone numbers, emails, Aadhaar, PAN, ...) with labels
    such as [NAME] before text is stored or sent to a model (rule 11)."""

    @abstractmethod
    def redact(self, text: str, keep: Sequence[str] = ()) -> Redacted:
        """Blocking (CPU work): call it in a thread. Names in `keep` (the business's own
        business and product names) are never treated as a person's name. Raises
        DocumentError for text in a language it can't protect."""


@dataclass(frozen=True)
class ModelReply:
    """What the answer model wrote, with the tokens it used (for the backend's usage feature)."""

    text: str
    model: str
    input_tokens: int
    output_tokens: int


class AnswerModelError(Exception):
    """The answer model did not answer (busy, limit reached, down or a bad reply). /ask: 503."""


class AnswerModel(ABC):
    """Writes the /ask answer from KB passages (Groq) as a JSON object. Raises AnswerModelError on
    failure."""

    @abstractmethod
    async def answer(self, system: str, user: str, max_tokens: int) -> ModelReply:
        """One chat completion. Nothing of the prompt or reply is logged."""

    @abstractmethod
    async def close(self) -> None:
        """Close the HTTP client. Called once, at shutdown."""


class StoreError(Exception):
    """An upload failed. The message holds no link, key or address."""


class BackupStore(ABC):
    """Where finished backup files go: Oracle Object Storage (India) for the full backup,
    Cloudflare R2 for the public content only."""

    @abstractmethod
    async def put(self, name: str, path: Path) -> None:
        """Upload one file under `name`. Raises StoreError if it was not stored."""


class MailError(Exception):
    """An alert email was not sent. The message holds no address or key."""


class Mailer(ABC):
    """Sends alert emails to the one address in the settings, never to a founder."""

    @abstractmethod
    async def send(self, subject: str, text: str) -> None:
        """Send one plain-text email. Raises MailError."""
