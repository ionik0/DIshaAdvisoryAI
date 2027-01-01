"""Security and request logging for every HTTP request, plus safe error responses.

``SecurityMiddleware`` (added once in app/main.py), for each request:
1. rejects a body that is too large (413) or sent without a length (411); uploads get a
   larger, fixed limit,
2. gives the request an ID, sent back in X-Request-ID,
3. adds security headers to every response, errors included,
4. turns an unexpected error into a plain 500 with the request ID, never internal details,
5. logs one line: request ID, method, path, status, ms.
It never logs bodies, query strings or headers, so question text never reaches the logs.
"""

from __future__ import annotations

import logging
import time
import uuid

from app.core.logging import trace_state

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.auth import NotAuthorisedError

log = logging.getLogger(__name__)

DOCS_PATHS = ("/docs", "/openapi.json")  # docs load scripts, so no strict CSP there (dev only)

_COMMON_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
_STRICT_CSP = {"Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"}
_HSTS = {"Strict-Transport-Security": "max-age=63072000; includeSubDomains"}
_BODY_METHODS = frozenset({"POST", "PUT", "PATCH"})
UPLOAD_PATHS = frozenset({"/documents"})
UPLOAD_BODY_BYTES = 14_500_000
"""A 10 MB file sent as base64 inside JSON (4/3 larger, plus the other fields). Only the upload
path gets this; every other path keeps max_body_bytes."""


def _error(status: int, detail: str, request_id: str) -> JSONResponse:
    return JSONResponse({"detail": detail, "request_id": request_id}, status_code=status)


class SecurityMiddleware:
    """See the module docstring."""

    def __init__(self, app: ASGIApp, *, max_body_bytes: int, production: bool) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes
        base = {**_COMMON_HEADERS, **(_HSTS if production else {})}
        self.docs_headers = base
        self.api_headers = {**base, **_STRICT_CSP}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        trace_token = trace_state.set(scope["state"])
        started = time.perf_counter()
        status = 500
        response_started = False
        extra = self.docs_headers if scope["path"].startswith(DOCS_PATHS) else self.api_headers

        async def send_with_headers(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                for name, value in extra.items():
                    headers[name] = value
                headers["X-Request-ID"] = request_id
            await send(message)

        try:
            problem = self._body_problem(scope)
            if problem is not None:
                await _error(*problem, request_id)(scope, receive, send_with_headers)
            else:
                await self.app(scope, receive, send_with_headers)
        except Exception:
            log.exception("unhandled error", extra={"request_id": request_id})
            if response_started:
                raise
            await _error(500, "Internal server error.", request_id)(
                scope, receive, send_with_headers
            )
        finally:
            log.info(
                "request",
                extra={
                    "request_id": request_id,
                    "method": scope["method"],
                    "path": scope["path"],  # never the query string or body
                    "status": status,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            trace_state.reset(trace_token)

    def _body_problem(self, scope: Scope) -> tuple[int, str] | None:
        """(status, message) if the body breaks the limits, else None."""
        length = dict(scope["headers"]).get(b"content-length")
        if length is None:
            return (411, "A Content-Length header is required.") if (
                scope["method"] in _BODY_METHODS
            ) else None
        if not length.isdigit():
            return 400, "Invalid Content-Length header."
        limit = UPLOAD_BODY_BYTES if scope["path"] in UPLOAD_PATHS else self.max_body_bytes
        if int(length) > limit:
            return 413, "Request body is too large."
        return None


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """422 saying where and what is wrong, without echoing submitted values, with the
    request ID like every other error."""
    errors = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
    return JSONResponse({"detail": errors, "request_id": request.state.request_id},
                        status_code=422)


async def not_authorised(request: Request, exc: NotAuthorisedError) -> JSONResponse:
    """401 with a fixed message; the reason goes only to the log (a security event)."""
    request_id = request.state.request_id
    log.warning("signature rejected", extra={"request_id": request_id, "reason": exc.reason})
    return _error(401, "Not authorised.", request_id)


async def service_unavailable(request: Request, exc: Exception) -> JSONResponse:
    """503 when a database is down or not set up here. Which and why goes only to the log."""
    request_id = request.state.request_id
    log.warning("service unavailable", extra={"request_id": request_id, "reason": str(exc)})
    return _error(503, "Service temporarily unavailable.", request_id)


async def bad_document(request: Request, exc: Exception) -> JSONResponse:
    """422 with the reader's message, which is written for the founder and holds no file
    contents (DocumentError)."""
    return _error(422, str(exc), request.state.request_id)


async def too_many(request: Request, exc: Exception) -> JSONResponse:
    """429: a shared daily limit is used up. The message is written for the founder."""
    return _error(429, str(exc), request.state.request_id)


_HTTP_MESSAGES = {
    400: "The request body could not be read.",
    404: "Not found.",
    405: "Method not allowed.",
}


async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    """FastAPI's own errors (a body that isn't readable text, an unknown path, a wrong method)
    get the same shape as ours: a fixed message and the request ID, nothing from the input."""
    response = _error(exc.status_code, _HTTP_MESSAGES.get(exc.status_code, "Request refused."),
                      request.state.request_id)
    if exc.headers:  # e.g. Allow on a 405
        response.headers.update(exc.headers)
    return response


async def not_found(request: Request, exc: Exception) -> JSONResponse:
    """404 for an object that doesn't exist or belongs to another business, so IDs can't be
    probed (rule 23). The ID is not echoed."""
    return _error(404, "Not found.", request.state.request_id)


async def conflict(request: Request, exc: Exception) -> JSONResponse:
    """409: the document is already stored. The ID is not echoed."""
    return _error(409, "This document is already stored. Delete it first to replace it.",
                  request.state.request_id)
