"""The boardroom: one founder question in, one verdict out (docs/BOARD.md, "Request flow").

run() is an async generator of server-sent events, so the founder sees progress:
  status (reading) -> status (planning) -> status (searching) -> agent_started / agent_done ...
  -> status (writing) -> verdict, or clarify, or error.
Steps:
1. Business profile and this session's recent messages; personal details removed once (rule 11).
2. The Strategist plans: it picks executives; code keeps only those on the founder's plan
   (rules 18 and 30). It may ask one clarifying question instead. It also writes the question
   as one standalone question for the knowledge base.
2b. Disha's knowledge base is searched once per picked executive, at the same time (knowledge
   feature). Each gets its passages and benchmark figures, with source tags. If the KB is not
   set up or does not answer, the board goes on without it.
3. Round 1: the picked agents work at the same time (rule 37). Round 2 (they see each other's
   findings) only on plans that have it (docs/ANSWERS.md, row 51).
4. The Strategist writes the verdict. Code checks its shape and that every money amount,
   percentage and large number came from the founder or a calculator (or is a KB benchmark
   figure from this session with its tag next to it), with one fix-up retry (row 52).
5. Question, answer, verdict and agent outputs are saved. Once the answer is saved the board
   session is used. If our side fails before that, it goes back to the founder's quota. A
   clarifying question gives it back too, but still counts toward today's fair-use limit. If
   the founder leaves (closes the tab) after a model call, it stays used, so a session can't
   be run for free by leaving just before the answer.
6. Every model call goes through a usage Meter; the session's tokens and cost are saved at the
   end, also after a failure or a dropped connection (rule 20).
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache

from pydantic import ValidationError

from app.core.db import Databases, DatabaseUnavailableError
from app.core.ports import (
    LLM,
    Counters,
    CountersUnavailableError,
    KbFigure,
    KbResult,
    KnowledgeBase,
    LLMBusyError,
    LLMError,
    LLMOutputError,
    Redactor,
)
from app.features.agents import service as agents
from app.features.agents.service import AgentResult, BoardContext
from app.features.boardroom.config import (
    HISTORY_ANSWER_CHARS,
    HISTORY_MESSAGES,
    HISTORY_QUESTION_CHARS,
    PLAN_MAX_TOKENS,
    PLAN_REASONING,
    PROMPTS_DIR,
    STRATEGIST_MODELS,
    VERDICT_MAX_TOKENS,
    VERDICT_REASONING,
)
from app.features.boardroom.models import StrategistPlan
from app.features.businesses import service as businesses
from app.features.knowledge import service as knowledge
from app.features.memory import service as memory
from app.features.monitoring import service as monitoring
from app.features.plans import service as plans
from app.features.plans.service import AgentRole, ModelTier, Plan
from app.features.quotas import service as quotas
from app.features.quotas.service import Reservation
from app.features.sessions import service as sessions
from app.features.sessions.service import MAX_QUESTION_CHARS, ChatRef, MessageOut, Role
from app.features.usage import service as usage
from app.features.users.service import CurrentUser
from app.features.verdicts import service as verdicts
from app.features.verdicts.service import Verdict, VerdictOutputError

__all__ = ["Board", "BoardFailedError", "models_for", "run", "sse"]

log = logging.getLogger(__name__)

class BoardFailedError(Exception):
    """The board couldn't produce a usable answer (bad model output twice, no agent answered)."""


@dataclass(frozen=True)
class Board:
    """Everything one session needs, gathered by the route."""

    databases: Databases
    counters: Counters
    llm: LLM
    redactor: Redactor
    knowledge: KnowledgeBase | None = None  # None: the KB is not set up here


def sse(event: str, data: dict[str, object]) -> str:
    """One server-sent event."""
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@lru_cache
def _prompt(name: str) -> str:
    return agents.read_prompt(PROMPTS_DIR / name)


def _strategist_model(plan: Plan) -> str:
    model = STRATEGIST_MODELS.get(plan.models)
    if model is None:
        raise BoardFailedError(f"No approved Strategist model for the {plan.name} plan yet.")
    return model


def models_for(plan: Plan) -> list[str]:
    """Every model a session on this plan may call, for the spending check before it starts.
    BoardFailedError when the plan has no approved model yet."""
    try:
        specialist = agents.model_for(plan)
    except RuntimeError as exc:
        raise BoardFailedError(f"No approved model for the {plan.name} plan yet.") from exc
    return [_strategist_model(plan), specialist]


# --- context ----------------------------------------------------------------------------------


def _profile(business: businesses.BusinessOut) -> str:
    """The business facts the board may use, one per line."""
    lines = [
        f"Name: {business.name}",
        f"Industry: {business.industry.value}",
        f"Size: {business.size.value}, team of {business.team_size} including founders",
    ]
    if business.capital_inr is not None:
        lines.append(f"Capital: ₹{business.capital_inr}")
    if business.users is not None:
        lines.append(f"Users: {business.users}")
    if business.paying_users is not None:
        lines.append(f"Paying users: {business.paying_users}")
    return "\n".join(lines)


def _history(messages: list[MessageOut], summaries: dict[str, str]) -> str:
    """The last questions and answers of this session: each answer as its short verdict summary
    when there is one (the rolling window, docs/BOARD.md), otherwise cut short."""
    if not messages:
        return ""
    lines = ["Earlier in this session:"]
    for message in messages:
        if message.role is Role.FOUNDER:
            lines.append(f"Founder: {message.content[:HISTORY_QUESTION_CHARS]}")
        else:
            answer = summaries.get(message.message_id) or message.content[:HISTORY_ANSWER_CHARS]
            lines.append(f"Board: {answer}")
    return "\n".join(lines)


def _findings(results: list[AgentResult]) -> str:
    """The agents' findings and exact calculation results, for the Strategist."""
    blocks = []
    for result in results:
        finding = result.finding
        lines = [
            f"{result.role.value.upper()} (confidence {finding.confidence.value}):",
            finding.summary,
        ]
        lines += [f"- {point}" for point in finding.points]
        lines += [f"Risk: {risk}" for risk in finding.risks]
        lines += [f"Needs from founder: {item}" for item in finding.questions_for_founder]
        for calc in result.calculations:
            if calc.result is not None:
                lines.append(f"Calculation {calc.result.name}: {calc.result.message}")
            else:
                lines.append(f"Calculation {calc.request.calculator}: not run ({calc.error})")
        blocks.append("\n".join(lines))
    if not blocks:
        return "Executives' findings: none (answer from the question and business details)."
    return "Executives' findings:\n\n" + "\n\n".join(blocks)


def _number_sources(
    question: str, profile: str, history: str, results: list[AgentResult]
) -> list[str]:
    """Where the verdict's numbers may come from: the founder and the calculators, never the
    agents' own text (rule 19). The history goes last: the check combines only the first
    numbers it finds (verdicts.numbers.MAX_OPERANDS)."""
    sources = [question, profile]
    for result in results:
        for calc in result.calculations:
            if calc.result is not None:
                inputs = " ".join(str(value) for value in calc.request.inputs.values())
                sources.append(f"{calc.result.message} {calc.result.value} {inputs}")
    sources.append(history)
    return sources


# --- the Strategist ---------------------------------------------------------------------------


async def _plan(llm: LLM, plan: Plan, context: BoardContext) -> StrategistPlan:
    """Which executives to run, kept to the plan's allow-list, or a clarifying question; and the
    standalone question for the knowledge base."""
    allowed = {role.value: role for role in plan.agents if role is not AgentRole.STRATEGIST}
    system = _prompt("strategist_plan.md").replace("{agents}", ", ".join(allowed))
    user = agents.board_message(system, context)
    try:
        reply = await llm.complete(_strategist_model(plan), system, user, PLAN_MAX_TOKENS, True,
                                   reasoning=PLAN_REASONING)
        answer = StrategistPlan.model_validate(json.loads(reply.text))
    except (ValueError, ValidationError, LLMOutputError) as exc:
        raise BoardFailedError("plan in the wrong format") from exc

    # Keep only executives on the plan, each once; drop anything else the model wrote.
    picked: list[AgentRole] = []
    for name in answer.executives:
        role = allowed.get(name)
        if role is not None and role not in picked:
            picked.append(role)
    if len(picked) != len(answer.executives):
        log.warning("strategist picks dropped", extra={"asked": len(answer.executives)})
    plans.check_board(plan.id, picked)
    return answer.model_copy(update={"executives": picked})


async def _verdict(
    llm: LLM,
    plan: Plan,
    context: BoardContext,
    results: list[AgentResult],
    sources: list[str],
    figures: list[KbFigure],
    tags: list[str],
) -> Verdict:
    """The verdict, checked; one fix-up retry if its shape or its numbers are wrong."""
    system = _prompt("strategist_verdict.md")
    figures_note = knowledge.figures_note(figures)
    notes = _findings(results) + (f"\n\n{figures_note}" if figures_note else "")
    user = agents.board_message(system, agents.with_background(context, notes))
    model = _strategist_model(plan)
    note = ""
    for attempt in range(2):
        try:
            reply = await llm.complete(model, system, user + note, VERDICT_MAX_TOKENS, True,
                                       reasoning=VERDICT_REASONING)
            verdict = verdicts.parse(reply.text)
        except (VerdictOutputError, LLMOutputError):  # broken JSON, ours or the provider's check
            note = "\n\nYour last reply was not the required JSON object. Reply with it only."
            continue
        bad_numbers = verdicts.unverified_numbers(verdict, sources, figures, tags)
        if not bad_numbers:
            return verdict
        log.warning("verdict numbers not from tools", extra={"count": len(bad_numbers),
                                                             "try": attempt})
        note = (
            "\n\nYour last reply used numbers that are not in the founder's message, the business "
            "details or the calculation results, and are not a benchmark figure with its tag "
            f"next to it: {', '.join(bad_numbers[:10])}. Rewrite it without them. "
            "Use concise, qualitative steps. Omit example prices, quantities, percentages, "
            "dates and numbered lists unless needed and supported by those sources."
        )
    raise BoardFailedError("verdict failed the checks twice")


# --- agents -----------------------------------------------------------------------------------


async def _run_agents(
    llm: LLM, plan: Plan, jobs: list[tuple[AgentRole, BoardContext]], results: list[AgentResult]
) -> AsyncIterator[str]:
    """Run the agents at the same time (rule 37). Each finished result is added to `results`
    and reported as an event. Retry malformed output once if this is the only specialist.
    In a group, keep the usable answers. A busy or broken model API stops all of them."""
    for role, _ in jobs:
        yield sse("agent_started", {"agent": role.value})
    tasks = {
        asyncio.create_task(agents.run_agent(llm, role, plan, context)): role
        for role, context in jobs
    }
    try:
        pending = set(tasks)
        while pending:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                try:
                    result = task.result()
                except agents.AgentOutputError:
                    if len(jobs) != 1:
                        yield sse("agent_done", {"agent": tasks[task].value, "ok": False})
                        continue
                    role, context = jobs[0]
                    try:
                        result = await agents.run_agent(llm, role, plan, context, repair=True)
                    except agents.AgentOutputError:
                        yield sse("agent_done", {"agent": role.value, "ok": False})
                        continue
                results.append(result)
                yield sse("agent_done", {"agent": result.role.value, "ok": True})
    finally:
        for task in tasks:  # stops any still running, after an error or a lost connection
            task.cancel()


async def _search(
    kb: KnowledgeBase,
    redactor: Redactor,
    plan: Plan,
    business: businesses.BusinessOut,
    context: BoardContext,
    kb_query: str | None,
    picked: list[AgentRole],
) -> dict[AgentRole, KbResult]:
    """The knowledge base's passages for each picked executive. The Strategist's standalone
    question is sent, or the founder's own question if it wrote none; personal details are
    removed from it again first (it is model output, rule 30)."""
    query = (kb_query or "").strip() or context.question
    query = (await redactor.redact(query))[:MAX_QUESTION_CHARS]
    profile = knowledge.profile_for(business, plan)
    return await knowledge.search(kb, query, business.business_id, profile, picked)


def _in_order(results: list[AgentResult], order: list[AgentRole]) -> list[AgentResult]:
    by_role = {result.role: result for result in results}
    return [by_role[role] for role in order if role in by_role]


# --- the session ------------------------------------------------------------------------------

SHORT_WAIT_S = 60  # up to this wait, the founder is told "try again in a minute"


def _busy_detail(retry_after_s: float | None) -> str:
    """What the founder reads when the model provider is busy. A longer wait than a minute means
    a daily limit was reached (Groq's free tier: 100 requests or 200,000 tokens a day per model,
    docs/BOARD.md), so the message says roughly how long instead of "a minute"."""
    if retry_after_s is None or retry_after_s <= SHORT_WAIT_S:
        return "The board is busy. Please try again in a minute."
    minutes = math.ceil(retry_after_s / 60)
    if minutes < 60:
        wait = f"about {minutes} minutes"
    else:
        hours = math.ceil(minutes / 60)
        wait = "about 1 hour" if hours == 1 else f"about {hours} hours"
    return f"The board has reached its limit for now. Please try again in {wait}."


class _End(Enum):
    """How a session ended. It decides what happens to the board session the route reserved."""

    # The two states a session is in while it runs. If one is still set at the end, the
    # founder left (the connection dropped).
    NOT_STARTED = "not_started"  # no model call yet: leaving now gives everything back
    UNFINISHED = "unfinished"  # model calls started: leaving now keeps the session used
    # How it ended.
    ANSWERED = "answered"  # the answer was saved: the session is used
    CLARIFIED = "clarified"  # a clarifying question: the session goes back, fair use counts
    FAILED = "failed"  # our side failed before the answer: everything goes back


def _failed(end: _End) -> _End:
    """An error before the answer was saved fails the session; after it, the answer stands."""
    if end in (_End.NOT_STARTED, _End.UNFINISHED):
        return _End.FAILED
    return end


# The end-of-session bookkeeping runs as its own task (see run()). This set holds each task
# until it finishes, because asyncio keeps only a weak reference to a running task.
_SETTLING: set[asyncio.Task[None]] = set()


async def _settle(
    board: Board, llm: usage.Meter, user: CurrentUser, chat: ChatRef, reservation: Reservation,
    end: _End,
) -> None:
    """Give the board session back or keep it, then save the session's model usage. A database
    or Redis problem is logged, not raised, because this runs in run()'s `finally`."""
    if end in (_End.NOT_STARTED, _End.UNFINISHED):
        log.warning("board session dropped", extra={"step": end.value})  # rule 26
    try:
        if end in (_End.FAILED, _End.NOT_STARTED):  # nothing kept, or nothing spent
            await quotas.refund(board.databases, board.counters, reservation)
        elif end is _End.CLARIFIED:
            await quotas.refund(board.databases, board.counters, reservation,
                                fair_use_too=False)
    except (DatabaseUnavailableError, CountersUnavailableError) as exc:
        log.error("board session not given back", extra={"error": type(exc).__name__})
    finally:
        # Saved however the session ended: the model calls were made (and paid for).
        await usage.record(board.databases, llm, user.user_id, chat.business_id, chat.chat_id,
                           reservation.kind.value)


async def run(
    board: Board,
    user: CurrentUser,
    chat: ChatRef,
    question: str,
    reservation: Reservation,
    plan: Plan,
) -> AsyncIterator[str]:
    """One board session on the founder's plan, as server-sent events. The route reserved one
    board session from the quota; _settle() decides at the end whether it goes back (_End)."""
    started = time.perf_counter()
    end = _End.NOT_STARTED
    busy_seen = False
    llm = usage.Meter(board.llm)  # counts every model call of this session (rule 20)
    try:
        first: dict[str, object] = {"step": "reading"}
        if plan.models is ModelTier.STANDARD:
            # Pro after its premium sessions: the page tells the founder (docs/ANSWERS.md row 143).
            first["models"] = "standard"
        yield sse("status", first)
        business = await businesses.get(board.databases, user, chat.business_id)
        recent, summaries, facts = await asyncio.gather(
            sessions.recent_messages(board.databases, chat, HISTORY_MESSAGES),
            verdicts.recent_summaries(board.databases, chat, HISTORY_MESSAGES // 2),
            memory.context_lines(board.databases, chat.business_id),
        )
        profile = "\n".join(part for part in (_profile(business), facts) if part)
        history = _history(recent, summaries)
        context = await agents.prepare_context(board.redactor, question, profile, history)

        yield sse("status", {"step": "planning"})
        end = _End.UNFINISHED  # the first model call starts now
        planned = await _plan(llm, plan, context)
        picked = [AgentRole(name) for name in planned.executives]
        clarify = planned.clarifying_question
        if not picked and clarify:
            await sessions.add_message(board.databases, chat, Role.FOUNDER, question)
            message = await sessions.add_message(board.databases, chat, Role.BOARD, clarify)
            end = _End.CLARIFIED  # no verdict: the board session goes back (finally)
            yield sse("clarify", {"question": clarify, "message_id": message.message_id})
            return

        found: dict[AgentRole, KbResult] = {}
        if picked and board.knowledge is not None:
            yield sse("status", {"step": "searching"})
            found = await _search(board.knowledge, board.redactor, plan, business, context,
                                  planned.kb_query, picked)
        # Each executive's own context: the session's, with its knowledge passages in front.
        own: dict[AgentRole, BoardContext] = {}
        for role in picked:
            extra = knowledge.background(found[role]) if role in found else ""
            own[role] = agents.with_background(context, extra) if extra else context

        results: list[AgentResult] = []
        async for event in _run_agents(llm, plan, [(r, own[r]) for r in picked], results):
            yield event
        if picked and not results:
            raise BoardFailedError("no agent answered")
        results = _in_order(results, picked)

        if plan.discussion_round and len(results) > 1:
            yield sse("status", {"step": "discussing"})
            jobs = [
                (r.role, agents.with_background(
                    own[r.role], _findings([o for o in results if o.role is not r.role])))
                for r in results
            ]
            second: list[AgentResult] = []
            async for event in _run_agents(llm, plan, jobs, second):
                yield event
            latest = {result.role: result for result in results}
            latest.update({result.role: result for result in second})
            results = _in_order(list(latest.values()), picked)

        yield sse("status", {"step": "writing"})
        sources = _number_sources(question, profile, history, results)
        figures = knowledge.figures(found.values())
        tags = knowledge.tags(found.values())
        verdict = await _verdict(llm, plan, context, results, sources, figures, tags)

        await sessions.add_message(board.databases, chat, Role.FOUNDER, question)
        message = await sessions.add_message(board.databases, chat, Role.BOARD, verdict.answer)
        # The answer is in the session now (the founder sees it on reload), so the board
        # session is used even if saving the verdict details below fails.
        end = _End.ANSWERED
        cited = knowledge.cited_chunk_ids(found.values(), verdicts.all_text(verdict))
        verdict_id = await verdicts.save(
            board.databases, chat.messages_db, chat.chat_id, chat.business_id,
            message.message_id, verdict, results, kb_chunk_ids=cited,
        )
        yield sse(
            "verdict",
            {
                "verdict": verdict.model_dump(mode="json"),
                "message_id": message.message_id,
                "verdict_id": verdict_id,
                "agents": [result.role.value for result in results],
                "calculations": [
                    calc.result.model_dump(mode="json")
                    for result in results
                    for calc in result.calculations
                    if calc.result is not None
                ],
            },
        )
        # Facts the Strategist spotted wait for the founder to confirm them (memory).
        spotted = await memory.add_spotted(
            board.databases, chat.business_id, chat.chat_id, verdict.new_facts, question
        )
        if spotted:
            yield sse("facts", {"pending": [fact.model_dump(mode="json") for fact in spotted]})
        log.info(
            "board session done",
            extra={
                "plan": plan.id.value,
                "agents": len(results),
                "verdict": verdict.verdict.value,
                "agent_tokens": sum(r.input_tokens + r.output_tokens for r in results),
                "ms": round((time.perf_counter() - started) * 1000),
            },
        )
    except LLMBusyError as busy:
        busy_seen = True
        end = _failed(end)
        yield sse("error", {"code": "board_busy", "detail": _busy_detail(busy.retry_after_s)})
    except (BoardFailedError, LLMError, VerdictOutputError) as exc:
        end = _failed(end)
        log.warning("board session failed", extra={"category": type(exc).__name__})
        yield sse("error", {"code": "board_failed",
                            "detail": "The board could not finish this answer. Please try again."})
    except (DatabaseUnavailableError, CountersUnavailableError):
        end = _failed(end)
        yield sse("error", {"code": "unavailable", "detail": "Service temporarily unavailable."})
    except Exception:  # a bug on our side
        end = _failed(end)
        raise
    finally:
        elapsed_ms = round((time.perf_counter() - started) * 1000)
        log.info("board outcome", extra={"outcome": end.value, "busy": busy_seen, "ms": elapsed_ms})
        # When the founder closes the tab, the server cancels this stream, and a cancelled task
        # can't await anything more (docs/SECURITY_UPDATES.md, 2026-12-28). So the bookkeeping
        # runs as its own task, which finishes even then; shield() waits for it otherwise.
        settle = asyncio.create_task(_settle(board, llm, user, chat, reservation, end))
        _SETTLING.add(settle)
        settle.add_done_callback(_SETTLING.discard)
        metrics = asyncio.create_task(monitoring.record(
            board.counters, end.value, busy_seen, elapsed_ms,
            sum(t.calls for t in llm.totals.values()),
            sum(t.input_tokens + t.output_tokens for t in llm.totals.values()),
        ))
        _SETTLING.add(metrics)
        metrics.add_done_callback(_SETTLING.discard)
        await asyncio.shield(settle)
