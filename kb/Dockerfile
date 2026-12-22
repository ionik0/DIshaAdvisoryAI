# KB image (Slice 7c). Built on the server from kb/ by deploy/compose.kb.yml; works on ARM and x86.
# Both images are pinned by digest: the same bytes every build. To update one, change tag and digest
# together. No secrets and no models go in: they are mounted at run time (see .dockerignore).
FROM ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f AS uv

FROM python:3.13.18-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS packages
COPY --from=uv /uv /bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_NO_CACHE=1
WORKDIR /app
# Packages first, so a code change does not install them again. --locked: hashes from uv.lock.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.13.18-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
WORKDIR /app
COPY --from=packages /app/.venv .venv
COPY alembic.ini ./
COPY migrations migrations
COPY scripts scripts
COPY content content
COPY app app
# A user with no name, no home and no right to change the code.
USER 10001:10001
EXPOSE 8100
# One worker only: the models, web cache and daily caps live in the process (kb/CLAUDE.md).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100", "--no-server-header", "--no-access-log", "--no-proxy-headers"]
