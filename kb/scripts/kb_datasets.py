"""Fetch official figures (content/datasets.toml) and load them as benchmarks (run from kb/).

    uv run python scripts/kb_datasets.py check               # validate the figure list, offline
    uv run python scripts/kb_datasets.py preview             # fetch and show; saves nothing
    uv run python scripts/kb_datasets.py load --actor NAME   # fetch + save as one pending batch

load needs DB_KB_DSN and the write user in kb/.env (no models needed). Nothing goes live until
`kb_content.py approve` (K2); one failed fetch saves nothing (K12).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KB))

from app.adapters.datagovin.client import DataGovInSource  # noqa: E402
from app.adapters.oracle.database import open_databases  # noqa: E402
from app.adapters.secformd.client import SecFormDSource  # noqa: E402
from app.adapters.worldbank.client import WorldBankSource  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.models import india_today  # noqa: E402
from app.core.ports import SeriesSource  # noqa: E402
from app.features.datasets import service  # noqa: E402
from app.features.ingestion import service as ingestion  # noqa: E402
from app.features.ingestion.files import read_register  # noqa: E402

CONTENT = KB / "content"


def open_sources(settings: Settings) -> dict[str, SeriesSource]:
    """source id (sources.toml) -> its loader. data.gov.in needs a key and SEC a contact email;
    without one that source is left out, and any of its figures stops the run with "No loader
    set up"."""
    sources: dict[str, SeriesSource] = {"world-bank": WorldBankSource(settings)}
    if settings.data_gov_in_api_key.get_secret_value():
        sources["data-gov-in"] = DataGovInSource(settings)
    if settings.sec_contact_email.get_secret_value():
        sources["sec-form-d"] = SecFormDSource(settings)
    return sources


async def run(args: argparse.Namespace) -> None:
    today = india_today()
    register = read_register(CONTENT / "sources.toml")
    figures = service.read_figures(CONTENT / "datasets.toml")
    if args.command == "check":
        service.check_figures(figures, register, today)
        print(f"ok: {len(figures)} figures from {len({f.source for f in figures})} sources")
        return

    settings = Settings()
    reader, writer = open_databases(settings) if args.command == "load" else (None, None)
    if args.command == "load" and writer is None:  # fail before any network call
        raise SystemExit("load needs DB_KB_DSN and DB_KB_WRITE_USER in kb/.env")
    sources = open_sources(settings)
    try:
        collected = await service.collect(figures, sources, register, today,
                                          preview=args.command == "preview")
        for b in collected.benchmarks:
            flag = "about" if b.indicative else ""
            print(f"{b.benchmark_id:60} {b.value:>16} {b.unit:8} {flag}")
        for figure, reason in collected.skipped:
            print(f"skipped {service.figure_name(figure)}: {reason}")
        for failure in collected.failed:
            print(f"failed {failure}")
        print(f"{len(collected.benchmarks)} figures, {len(collected.skipped)} skipped, "
              f"{len(collected.failed)} failed")
        if writer is not None:
            result = await ingestion.load_batch(writer, None, register, [],
                                                collected.benchmarks, args.actor)
            print(f"loaded batch {result.batch_id}: {result.benchmark_count} figures "
                  "(pending review)")
    finally:
        for source in sources.values():
            await source.close()
        for database in (reader, writer):
            if database is not None:
                await database.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    commands.add_parser("preview")
    commands.add_parser("load").add_argument("--actor", required=True)
    try:
        asyncio.run(run(parser.parse_args()))
    except service.DatasetError as exc:
        raise SystemExit(f"refused: {exc}") from exc


if __name__ == "__main__":
    main()
