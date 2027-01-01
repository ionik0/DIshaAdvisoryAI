"""Security and request logging for every HTTP request, plus safe error responses.

``SecurityMiddleware`` is one thin layer, added by install() to both apps (the founders' API in
app/main.py and the admin API in app/admin_main.py). For each request it:
1. rejects a body that is too large (413) or a body sent without a length (411); only a file
   upload (POST to UPLOAD_PATH) may be larger, up to UPLOAD_MAX_BODY_BYTES,
2. gives the request an ID, sent back in the X-Request-ID header,
3. adds security headers to every response, errors included,
4. turns an unexpected error into a plain 500 with the request ID, never internal details,
5. logs one line: request ID, method, path, status and time in ms.
It never logs bodies, query strings, headers or IP addresses, so no personal data reaches the logs.
"""

from __future__ import annotations

import logging
import re
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.db import DatabaseUnavailableError
from app.core.logging import request_trace
from app.core.ports import (
    AccountDirectoryError,
    CountersUnavailableError,
    LLMBusyError,
    LLMError,
)

log = logging.getLogger(__name__)

# FastAPI's docs pages load scripts, so the strict Content-Security-Policy is not sent there.
# In production the docs are switched off, so every response gets the strict policy.
DOCS_PATHS = ("/docs", "/openapi.json")

_COMMON_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
_STRICT_CSP = {"Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"}
_HSTS = {"Strict-Transport-Security": "max-age=63072000; includeSubDomains"}

# Methods that carry a body and must say how long it is.
_BODY_METHODS = frozenset({"POST", "PUT", "PATCH"})

# The one route that takes a file: a founder's document as base64 JSON (uploads feature). A
# 10 MB file is 13,981,016 base64 characters; the rest is room for the other JSON fields.
UPLOAD_PATH = re.compile(r"^/api/businesses/[0-9a-f]{32}/documents$")
UPLOAD_MAX_BODY_BYTES = 14_200_000


def _error(status: int, detail: str, request_id: str) -> JSONResponse:
    return JSONResponse({"detail": detail, "request_id": request_id}, status_code=status)


class SecurityMiddleware:
    """See the module docstring."""

    def __init__(self, app: ASGIApp, *, max_body_bytes: int, production: bool) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes
        # Header sets are built once here, not on every request.
        base = {**_COMMON_HEADERS, **(_HSTS if production else {})}
        self.docs_headers = base
        self.api_headers = {**base, **_STRICT_CSP}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":  # startup/shutdown messages pass straight through
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex
        trace_token = request_trace.set(request_id)
        scope.setdefault("state", {})["request_id"] = request_id  # error handlers read it
        started = time.perf_counter()
        status = 500
        response_started = False
        headers_to_add = (
            self.docs_headers if scope["path"].startswith(DOCS_PATHS) else self.api_headers
        )

        async def send_with_headers(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                for name, value in headers_to_add.items():
                    headers[name] = value
                headers["X-Request-ID"] = request_id
            await send(message)

        try:
            problem = self._body_problem(scope)
            if problem is not None:
                response = _error(problem[0], problem[1], request_id)
                await response(scope, receive, send_with_headers)
            else:
                await self.app(scope, receive, send_with_headers)
        except Exception:
            log.exception("unhandled error", extra={"request_id": request_id})
            if response_started:
                raise  # too late for a clean 500; the server closes the connection
            response = _error(500, "Internal server error.", request_id)
            await response(scope, receive, send_with_headers)
        finally:
            log.info(
                "request",
                extra={
                    "request_id": request_id,
                    "method": scope["method"],
                    "path": scope["path"],  # path only: the query string may hold personal data
                    "status": status,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            request_trace.reset(trace_token)

    def _body_problem(self, scope: Scope) -> tuple[int, str] | None:
        """(status, message) if the request body breaks the limits, else None."""
        length = None
        for name, value in scope["headers"]:
            if name == b"content-length":
                length = value
                break
        if length is None:
            if scope["method"] in _BODY_METHODS:
                return 411, "A Content-Length header is required."
            return None
        if not length.isdigit():
            return 400, "Invalid Content-Length header."
        limit = self.max_body_bytes
        if scope["method"] == "POST" and UPLOAD_PATH.match(scope["path"]):
            limit = max(limit, UPLOAD_MAX_BODY_BYTES)
        if int(length) > limit:
            return 413, "Request body is too large."
        return None


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """422 that says where and what is wrong, without echoing the submitted values back."""
    errors = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


class ApiError(Exception):
    """An expected refusal a feature sends to the client, such as 403 or 409.

    ``detail`` is a fixed sentence written in code and ``code`` a short name the frontend can
    act on (for example "consent_required"). Neither ever holds input or internal details.
    """

    def __init__(
        self, status: int, code: str, detail: str, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.detail = detail
        self.headers = headers or {}  # for example Retry-After on a 429


async def api_error(request: Request, exc: ApiError) -> JSONResponse:
    """{"detail", "code", "request_id"} with the feature's status code."""
    request_id = request.state.request_id
    log.info("request refused", extra={"request_id": request_id, "code": exc.code})
    body = {"detail": exc.detail, "code": exc.code, "request_id": request_id}
    return JSONResponse(body, status_code=exc.status, headers=exc.headers)


class NotSignedInError(Exception):
    """The request has no valid sign-in token. The API answers 401.

    ``reason`` is a short code for the log ("no_token", "expired", ...), never the token.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


async def not_signed_in(request: Request, exc: NotSignedInError) -> JSONResponse:
    """401 that says only "Sign-in required." Why it failed goes to the log (a security event)."""
    request_id = request.state.request_id
    log.warning("sign-in rejected", extra={"request_id": request_id, "reason": exc.reason})
    response = _error(401, "Sign-in required.", request_id)
    response.headers["WWW-Authenticate"] = "Bearer"
    return response


async def service_unavailable(request: Request, exc: Exception) -> JSONResponse:
    """503 when something the request needs (a database, for now) is down or not set up here.

    The client may try again later. Which service failed, and why, goes only to the log.
    """
    request_id = request.state.request_id
    log.warning("service unavailable", extra={"request_id": request_id, "reason": str(exc)})
    return _error(503, "Service temporarily unavailable.", request_id)


def install(api: FastAPI, settings: Settings) -> None:
    """Add the CORS rule, SecurityMiddleware and the error handlers to an app. Both apps call
    this, so they share one set of protections and nothing is set up twice (rule 28)."""
    # The last middleware added is the outermost, so SecurityMiddleware sees every request first.
    if settings.cors_origins:
        api.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["Authorization", "Content-Type"],
            max_age=600,  # browsers cache the preflight for 10 minutes: fewer round trips
        )
    api.add_middleware(
        SecurityMiddleware,
        max_body_bytes=settings.max_body_bytes,
        production=settings.is_production,
    )
    api.add_exception_handler(RequestValidationError, validation_error)
    api.add_exception_handler(DatabaseUnavailableError, service_unavailable)
    api.add_exception_handler(CountersUnavailableError, service_unavailable)
    api.add_exception_handler(LLMBusyError, service_unavailable)
    api.add_exception_handler(LLMError, service_unavailable)
    api.add_exception_handler(AccountDirectoryError, service_unavailable)  # Clerk down (admin)
    api.add_exception_handler(NotSignedInError, not_signed_in)
    api.add_exception_handler(ApiError, api_error)
