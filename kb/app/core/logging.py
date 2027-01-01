"""Logging setup: one line per event, JSON in production and key=value in development.

Usage (standard Python logging):

    log = logging.getLogger(__name__)
    log.info("business created", extra={"business_id": business_id})

Fields passed in ``extra`` are added to the line. Never log personal data, secrets or tokens.
JSON lines also stop user text from faking extra log lines (a newline is escaped, not printed).
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar

# The signature dependency can add a trace ID to the current request's state.
trace_state: ContextVar[dict | None] = ContextVar("trace_state", default=None)

# Attributes every log record already has. Anything else on a record came from extra={...}.
_STANDARD_FIELDS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


class _Formatter(logging.Formatter):
    def __init__(self, json_lines: bool) -> None:
        super().__init__()
        self.json_lines = json_lines

    def format(self, record: logging.LogRecord) -> str:
        fields = {k: v for k, v in vars(record).items() if k not in _STANDARD_FIELDS}
        state = trace_state.get()
        if state and (trace_id := state.get("trace_id")):
            fields.setdefault("trace_id", trace_id)
        if self.json_lines:
            line = {
                "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
                "level": record.levelname,
                "logger": record.name,
                "msg": record.getMessage(),
                **fields,
            }
            if record.exc_info:
                line["exc"] = self.formatException(record.exc_info)
            return json.dumps(line, default=str)

        text = f"{record.levelname:<7} {record.name}: {record.getMessage()}"
        if fields:
            text += " | " + " ".join(f"{k}={v}" for k, v in fields.items())
        if record.exc_info:
            text += "\n" + self.formatException(record.exc_info)
        return text


def configure_logging(level: str, json_lines: bool) -> None:
    """Send all logs to stderr in one format. Safe to call more than once."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_Formatter(json_lines))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    # httpx logs every request's full URL at INFO; some APIs (data.gov.in) put the key in the
    # query string, and query strings never go into logs (rule 26).
    # httpx2 is the same library under another name, used by tokenizers' and spaCy's helpers.
    for noisy in ("httpx", "httpcore", "httpx2"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # Presidio warns about every label it doesn't use, on every upload, and RapidOCR logs each
    # empty picture: noise that would bury real events. Their errors still show.
    for chatty in ("presidio-analyzer", "RapidOCR"):
        logging.getLogger(chatty).setLevel(logging.ERROR)
