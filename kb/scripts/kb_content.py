"""Load Disha's content into the KB and manage the review queue (run from kb/).

    uv run python scripts/kb_content.py check              # validate content/, no DB, no models
    uv run python scripts/kb_content.py load --actor NAME  # embed + save as one pending batch
    uv run python scripts/kb_content.py queue              # batches waiting for review
    uv run python scripts/kb_content.py approve BATCH_ID --reviewer NAME
    uv run python scripts/kb_content.py hold BATCH_ID --reviewer NAME     # refuse a batch
    uv run python scripts/kb_content.py hold BATCH_ID --figure FIGURE_ID --reviewer NAME
                                                            # refuse one figure of a batch
    uv run python scripts/kb_content.py expire             # move past-date content to review
    uv run python scripts/kb_content.py retire about/02-consulting-model --reviewer NAME
                                                            # take one page offline (not deleted)
    uv run python scripts/kb_content.py retire-figure FIGURE_ID --reviewer NAME
                                                            # take one live figure offline

load needs DB_KB_DSN and the write user in kb/.env plus the downloaded models; nothing goes
live until approve (K2). Each command is one all-or-nothing transaction (K12). Versions are
matched by file (content/<folder>/<name>.md), so approving a page with a new title still retires
its old version; when you delete a content file, also run retire for it (ANSWERS 114).
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import sys
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KB))

from app.adapters.onnx.runtime import load_embedder  # noqa: E402
from app.adapters.oracle.database import open_databases  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.models import india_today  # noqa: E402
from app.features.ingestion import chunking, repository, service  # noqa: E402
from app.features.ingestion.files import read_items, read_register  # noqa: E402

CONTENT = KB / "content"


def _today() -> dt.date:
    return india_today()


def check() -> None:
    register = read_register(CONTENT / "sources.toml")
    items = read_items(CONTENT)
    service.check_batch(register, items, [])
    chunks = sum(len(chunking.split(item.text)) for item in items)
    print(f"ok: {len(items)} items, {chunks} passages, {len(register)} sources; none are drafts")


async def run(args: argparse.Namespace) -> None:
    settings = Settings()
    reader, writer = open_databases(settings)
    try:
        if args.command == "load":
            if writer is None:
                raise SystemExit("load needs DB_KB_DSN and DB_KB_WRITE_USER in kb/.env")
            register = read_register(CONTENT / "sources.toml")
            embedder = await asyncio.to_thread(load_embedder, settings)
            result = await service.load_batch(writer, embedder, register, read_items(CONTENT),
                                              [], args.actor)
            print(f"loaded batch {result.batch_id}: {result.chunk_count} passages (pending review)")
        elif args.command == "queue":
            if reader is None:
                raise SystemExit("queue needs DB_KB_DSN and DB_KB_READ_USER in kb/.env")
            for row in await repository.review_queue(reader):
                print(f"{row['batch_id']}  {row['status']:8}  {row['chunk_count']:5} passages")
        elif args.command == "approve":
            if writer is None:
                raise SystemExit("approve needs DB_KB_DSN and DB_KB_WRITE_USER in kb/.env")
            await service.approve_batch(writer, args.batch_id, args.reviewer, _today())
            print(f"approved batch {args.batch_id}: now live")
        elif args.command == "hold":
            if writer is None:
                raise SystemExit("hold needs DB_KB_DSN and DB_KB_WRITE_USER in kb/.env")
            if args.figure:
                changed = await service.hold_figure(writer, args.batch_id, args.figure,
                                                    args.reviewer)
                print(f"{args.figure}: refused, it will not go live" if changed
                      else f"{args.figure} is not waiting in that batch; nothing changed")
                return
            await service.hold_batch(writer, args.batch_id, args.reviewer)
            print(f"held batch {args.batch_id}: it will not go live; fix and load again")
        elif args.command == "retire":
            if writer is None:
                raise SystemExit("retire needs DB_KB_DSN and DB_KB_WRITE_USER in kb/.env")
            changed = await service.retire_item(writer, args.key, args.reviewer)
            print(f"retired {changed} passages of {args.key}" if changed
                  else f"nothing of {args.key} is in the KB; nothing changed")
        elif args.command == "retire-figure":
            if writer is None:
                raise SystemExit("retire-figure needs DB_KB_DSN and DB_KB_WRITE_USER in kb/.env")
            changed = await service.retire_figure(writer, args.figure_id, args.reviewer)
            print(f"{args.figure_id}: offline" if changed
                  else f"{args.figure_id} is not live; nothing changed")
        elif args.command == "expire":
            if writer is None:
                raise SystemExit("expire needs DB_KB_DSN and DB_KB_WRITE_USER in kb/.env")
            await service.expire_due(writer, _today())
            print("done: content past its date moved back to review")
    finally:
        for database in (reader, writer):
            if database is not None:
                await database.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    commands.add_parser("load").add_argument("--actor", required=True)
    commands.add_parser("queue")
    approve = commands.add_parser("approve")
    approve.add_argument("batch_id")
    approve.add_argument("--reviewer", required=True)
    hold = commands.add_parser("hold")
    hold.add_argument("batch_id")
    hold.add_argument("--figure", help="refuse only this figure: the ID in the figures email")
    hold.add_argument("--reviewer", required=True)
    commands.add_parser("expire")
    retire = commands.add_parser("retire")
    retire.add_argument("key", help="the content file, e.g. about/02-consulting-model")
    retire.add_argument("--reviewer", required=True)
    figure = commands.add_parser("retire-figure")
    figure.add_argument("figure_id", help="the ID in the figures email, starting with bm_")
    figure.add_argument("--reviewer", required=True)
    args = parser.parse_args()
    if args.command == "check":
        check()
    else:
        asyncio.run(run(args))


if __name__ == "__main__":
    main()
