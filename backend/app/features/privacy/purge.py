"""The DPDP deletion job and restores, from the command line (run from backend/).

    python -m app.features.privacy.purge due                    # what is due (changes nothing)
    python -m app.features.privacy.purge run                    # dry run: same as "due"
    python -m app.features.privacy.purge run --apply            # REMOVES the due data for good
    python -m app.features.privacy.purge restore-business <business_id>
    python -m app.features.privacy.purge restore-account <user_id>
    python -m app.features.privacy.purge reapply                # after restoring a backup: counts
    python -m app.features.privacy.purge reapply --apply        # marks it due again, KB deletes

The server runs "run --apply" once a day (infra, later). Uses the same settings as the API
(env vars or backend/.env). Prints counts only, never names or text.

"run --apply" needs the Maint DB (each deletion is recorded there first), and in production also
the KB; without them it refuses and removes nothing. After any restore of Alpha or the KB from a
backup, run "reapply --apply" and then "run --apply", so nothing deleted comes back.

CLAUDE.md Rule 0: "run --apply" and "reapply --apply" change client data for good. Claude never
runs them; a person runs them on purpose, and only against the databases they mean.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys

from app.core.config import get_settings
from app.core.container import build_account_directory, build_knowledge_base, open_databases
from app.core.logging import configure_logging
from app.features.privacy import service
from app.features.privacy.models import PurgeRefusedError, PurgeReport, ReapplyReport

_BUSINESS_ID = re.compile(r"[0-9a-f]{32}")
_USER_ID = re.compile(r"user_[A-Za-z0-9]{1,59}")


def _say(text: str) -> None:
    """Output for the person running the command (counts and short results only)."""
    sys.stdout.write(text + "\n")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.features.privacy.purge")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("due", help="Show what is due for removal. Changes nothing.")
    run = commands.add_parser("run", help="Remove what is due. A dry run without --apply.")
    run.add_argument("--apply", action="store_true", help="Really remove it, for good.")
    restore_business = commands.add_parser("restore-business", help="Bring back a business.")
    restore_business.add_argument("business_id")
    restore_account = commands.add_parser("restore-account", help="Bring back an account.")
    restore_account.add_argument("user_id")
    reapply = commands.add_parser(
        "reapply", help="After restoring a backup: find deleted data that came back."
    )
    reapply.add_argument(
        "--apply", action="store_true", help="Mark it due again and delete its KB files."
    )
    return parser


def _print_report(report: PurgeReport) -> None:
    verb = "Removed" if report.applied else "Due (dry run, nothing removed)"
    _say(f"{verb}: {report.businesses} businesses, {report.accounts} accounts.")
    if report.businesses_waiting:
        _say(f"Businesses waiting for the KB: {report.businesses_waiting} (next run tries again).")
    if report.accounts_waiting:
        _say(f"Accounts waiting for a later run: {report.accounts_waiting} (see the log).")
    for table, count in sorted(report.rows.items()):
        _say(f"  {table}: {count} rows")


def _print_reapply(report: ReapplyReport) -> None:
    _say(f"Deletion records: {report.records}.")
    _say(f"Came back after the restore: {report.businesses_back} businesses, "
         f"{report.accounts_back} accounts.")
    if not report.applied:
        _say("Dry run, nothing changed. Run 'reapply --apply', then 'run --apply'.")
        return
    _say(f"KB files deleted again: {report.kb_deleted} businesses.")
    if report.kb_failed:
        _say(f"The KB did not answer for {report.kb_failed} businesses: run reapply again.")
    _say("Marked due. Now run 'run --apply' to remove them (100 per run).")


async def _main(args: argparse.Namespace) -> int:
    settings = get_settings()
    configure_logging(settings.log_level, json_lines=settings.is_production)
    databases = await open_databases(settings)
    accounts = build_account_directory(settings)
    kb = build_knowledge_base(settings)
    kb_required = settings.is_production  # locally the KB may be missing; never in production
    try:
        if args.command in ("due", "run"):
            apply = args.command == "run" and args.apply
            report = await service.purge(
                databases, accounts, apply=apply, kb=kb, kb_required=kb_required
            )
            _print_report(report)
        elif args.command == "reapply":
            result = await service.reapply(
                databases, apply=args.apply, kb=kb, kb_required=kb_required
            )
            _print_reapply(result)
        elif args.command == "restore-business":
            if not _BUSINESS_ID.fullmatch(args.business_id):
                _say("A business ID is 32 lower-case hex characters.")
                return 2
            restored = await service.restore_business(
                databases, args.business_id, kb=kb, kb_required=kb_required
            )
            _say(restored.message)
        elif args.command == "restore-account":
            if not _USER_ID.fullmatch(args.user_id):
                _say("A user ID looks like user_2NNEqL2nrIRdJ194ndJqAHwEfxC.")
                return 2
            restored = await service.restore_account(
                databases, args.user_id, kb=kb, kb_required=kb_required
            )
            _say(restored.message)
    except PurgeRefusedError as refused:
        _say(str(refused))
        return 2
    finally:
        await databases.close()
        if accounts is not None:
            await accounts.close()
        if kb is not None:
            await kb.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(_main(_parser().parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
