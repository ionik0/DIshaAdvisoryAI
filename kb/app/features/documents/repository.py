"""SQL for founder documents. Fixed statements with bind variables only (rule 21).
Every statement names the business, so one business never touches another's rows (rule 9)."""

from __future__ import annotations

from array import array
from typing import LiteralString

from app.core.ports import Params, ReadDatabase

# A founder's document is live at once (status approved): it is their own data, nobody at
# Disha reviews it, and retrieval returns it only to the same business.
INSERT_PRIVATE_CHUNK = """
INSERT INTO kb_chunks (chunk_id, source_id, batch_id, collection, title, text, embedding,
    country, business_id, published_on, embed_model, status)
VALUES (:chunk_id, :source_id, :batch_id, 'uploads', :title, :text, :embedding,
    :country, :business_id, :published_on, :embed_model, 'approved')
"""

# Any business: a document ID is a UUID made by the backend, so a match means a resend.
DOCUMENT_EXISTS = """
SELECT 1 AS found FROM kb_chunks WHERE batch_id = :document_id FETCH FIRST 1 ROWS ONLY
"""


# One founder file (Rule 0: a hard delete of client data; both developers review changes here).
# Every statement names the business and the uploads collection, and runs under the privacy lock.
COUNT_DOCUMENT = """
SELECT COUNT(*) AS passages FROM kb_chunks
WHERE batch_id = :document_id AND business_id = :business_id AND collection = 'uploads'"""

DELETE_DOCUMENT_FEEDBACK: LiteralString = """
DELETE FROM kb_feedback
WHERE business_id = :business_id AND chunk_id IN (
    SELECT chunk_id FROM kb_chunks
    WHERE batch_id = :document_id AND business_id = :business_id AND collection = 'uploads')"""

DELETE_DOCUMENT: LiteralString = """
DELETE FROM kb_chunks
WHERE batch_id = :document_id AND business_id = :business_id AND collection = 'uploads'"""


def chunk_row(chunk_id: str, source_id: str, document_id: str, business_id: str, title: str,
              text: str, vector: list[float], country: str, published_on: object,
              embed_model: str) -> Params:
    return {
        "chunk_id": chunk_id, "source_id": source_id, "batch_id": document_id,
        "title": title, "text": text, "embedding": array("f", vector), "country": country,
        "business_id": business_id, "published_on": published_on,
        "embed_model": embed_model,
    }


async def document_exists(reader: ReadDatabase, document_id: str, business_id: str) -> bool:
    return await reader.fetch_one(DOCUMENT_EXISTS, {"document_id": document_id},
                                  business_id=business_id) is not None
