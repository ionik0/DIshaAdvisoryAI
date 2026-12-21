"""SQL for feedback. Statements that touch kb_feedback name one business in their WHERE (or
MERGE key) and run with that business set on the connection, so the privacy lock (VPD) stops
them from reaching any other business (K3). kb_feedback_totals has no business data."""

from __future__ import annotations

from typing import LiteralString

# Ten fixed bind slots (MAX_PASSAGES): unused ones are NULL and match nothing. The SQL text
# never changes with the input (rule 21).
SLOTS = tuple(f"c{i}" for i in range(10))

# The cited passages this business may see (shared, or its own and not hidden), with the
# business's earlier answer on each, in one round trip.
LOOKUP: LiteralString = """
SELECT c.chunk_id, c.business_id AS owner, f.verdict AS previous
FROM kb_chunks c
LEFT JOIN kb_feedback f ON f.chunk_id = c.chunk_id AND f.business_id = :business_id
WHERE c.chunk_id IN (:c0, :c1, :c2, :c3, :c4, :c5, :c6, :c7, :c8, :c9)
  AND (c.business_id IS NULL OR c.business_id = :business_id)
  AND c.hidden_at IS NULL
FETCH FIRST :limit ROWS ONLY"""

# One row per business per passage (unique index kb_feedback_one_ix): a new click replaces.
SAVE: LiteralString = """
MERGE INTO kb_feedback f
USING (SELECT :business_id AS business_id, :chunk_id AS chunk_id FROM dual) s
ON (f.business_id = s.business_id AND f.chunk_id = s.chunk_id)
WHEN MATCHED THEN UPDATE SET f.verdict = :verdict, f.note = :note, f.at = SYSTIMESTAMP
WHEN NOT MATCHED THEN INSERT (feedback_id, chunk_id, business_id, verdict, note)
    VALUES (:feedback_id, s.chunk_id, s.business_id, :verdict, :note)"""

# helpful and wrong are +1, 0 or -1 (a changed answer moves one count to the other).
COUNT: LiteralString = """
MERGE INTO kb_feedback_totals t
USING (SELECT :chunk_id AS chunk_id FROM dual) s
ON (t.chunk_id = s.chunk_id)
WHEN MATCHED THEN UPDATE SET t.helpful = t.helpful + :helpful, t.wrong = t.wrong + :wrong,
    t.updated_at = SYSTIMESTAMP
WHEN NOT MATCHED THEN INSERT (chunk_id, helpful, wrong)
    VALUES (s.chunk_id, GREATEST(:helpful, 0), GREATEST(:wrong, 0))"""

# Shared passages in use only (KB_READ, no business set): a founder's own files never appear,
# and a passage drops off once it is replaced (retired) or expires.
SUMMARY: LiteralString = """
SELECT t.chunk_id, c.source_id, c.title, t.helpful, t.wrong, t.updated_at
FROM kb_feedback_totals t
JOIN kb_chunks c ON c.chunk_id = t.chunk_id
WHERE c.business_id IS NULL AND c.status = 'approved'
ORDER BY t.wrong DESC, t.helpful ASC, t.chunk_id
FETCH FIRST :limit ROWS ONLY"""
