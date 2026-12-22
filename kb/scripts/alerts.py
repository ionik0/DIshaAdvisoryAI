"""Runs a scheduled job and emails its owner when it fails (used by kb_jobs.py and kb_backup.py).

Everything a job says is printed and, on failure, emailed. So a job may say only names, counts,
batch IDs and error types: never row text, founder data, keys or links.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from app.core.ports import Mailer, MailError

Say = Callable[[str], None]


async def send(mailer: Mailer | None, subject: str, text: str) -> bool:
    """True when sent, or when alerts are not set up; False when sending failed."""
    if mailer is None:
        print(f"email: not set up, so not sent: {subject}")
        return True
    try:
        await mailer.send(f"Disha KB: {subject}", text)
    except MailError as exc:
        print(f"email: FAILED ({exc})")
        return False
    print(f"email: sent: {subject}")
    return True


async def run_job(name: str, mailer: Mailer | None, work: Callable[[Say], Awaitable[bool]],
                  safe_errors: tuple[type[Exception], ...] = ()) -> bool:
    """Runs `work`; True when it worked. `safe_errors` are our own errors, whose text holds no
    data and may be shown; any other error shows its type only."""
    lines: list[str] = []

    def say(line: str) -> None:
        print(line)
        lines.append(line)

    try:
        ok = await work(say)
    except safe_errors as exc:
        say(f"{name}: FAILED ({exc})")
        ok = False
    except Exception as exc:  # noqa: BLE001 (reported by type, printed and emailed)
        say(f"{name}: FAILED ({type(exc).__name__})")
        ok = False
    if not ok:
        await send(mailer, f"{name} FAILED",
                   f"The {name} failed. What it reported:\n\n" + "\n".join(lines)
                   + "\n\nForward this to the developer. The job runs again tomorrow.")
    return ok
