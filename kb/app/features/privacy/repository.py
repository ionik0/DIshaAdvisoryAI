"""SQL for the privacy endpoints (KB_WRITE). Every statement names one business in its WHERE
and is also run with that business set on the connection, so the database's privacy lock (VPD)
stops it from touching any other business (K3)."""

from __future__ import annotations

from typing import LiteralString

COUNT_VISIBLE = """
SELECT COUNT(*) AS passages FROM kb_chunks
WHERE business_id = :business_id AND hidden_at IS NULL"""

COUNT_HIDDEN = """
SELECT COUNT(*) AS passages FROM kb_chunks
WHERE business_id = :business_id AND hidden_at IS NOT NULL"""

COUNT_ALL = """
SELECT (SELECT COUNT(*) FROM kb_chunks WHERE business_id = :business_id) AS passages,
       (SELECT COUNT(*) FROM kb_feedback WHERE business_id = :business_id) AS feedback
FROM dual"""

HIDE = """
UPDATE kb_chunks SET hidden_at = SYSTIMESTAMP
WHERE business_id = :business_id AND hidden_at IS NULL"""

RESTORE = """
UPDATE kb_chunks SET hidden_at = NULL
WHERE business_id = :business_id AND hidden_at IS NOT NULL"""

# The only hard deletes of client data in the KB (Rule 0: both developers review changes here).
DELETE_FEEDBACK: LiteralString = "DELETE FROM kb_feedback WHERE business_id = :business_id"
DELETE_PASSAGES: LiteralString = "DELETE FROM kb_chunks WHERE business_id = :business_id"
