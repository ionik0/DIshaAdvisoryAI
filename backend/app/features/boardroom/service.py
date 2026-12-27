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
5. Question, answer, verdict and agent outputs are saved. If no answer is saved, the board
   session goes back to the founder's quota.
6. Every model call goes through a usage Meter; the session's tokens and cost are saved at the
   end, also after a failure (rule 20).
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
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

_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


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
    text = (PROMPTS_DIR / name).read_text(encoding="utf-8")
    return _HTML_COMMENT.sub("", text).strip()  # drop the DRAFT note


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
            f"next to it: {', '.join(bad_numbers[:10])}. Rewrite it without them."
        )
    raise BoardFailedError("verdict failed the checks twice")


# --- agents -----------------------------------------------------------------------------------


async def _run_agents(
    llm: LLM, plan: Plan, jobs: list[tuple[AgentRole, BoardContext]], results: list[AgentResult]
) -> AsyncIterator[str]:
    """Run the agents at the same time (rule 37). Each finished result is added to `results`
    and reported as an event. An agent that answers in the wrong format is left out; a busy or
    broken model API stops all of them."""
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
                    yield sse("agent_done", {"agent": tasks[task].value, "ok": False})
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



async def run(
    board: Board,
    user: CurrentUser,
    chat: ChatRef,
    question: str,
    reservation: Reservation,
    plan: Plan,
) -> AsyncIterator[str]:
    """One board session on the founder's plan, as server-sent events. The route reserved one
    board session from the quota; it goes back unless a verdict is saved (a clarifying question
    doesn't use it up)."""
    started = time.perf_counter()
    keep_quota = False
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
        planned = await _plan(llm, plan, context)
        picked = [AgentRole(name) for name in planned.executives]
        clarify = planned.clarifying_question
        if not picked and clarify:
            await sessions.add_message(board.databases, chat, Role.FOUNDER, question)
            message = await sessions.add_message(board.databases, chat, Role.BOARD, clarify)
            yield sse("clarify", {"question": clarify, "message_id": message.message_id})
            return  # no verdict: the board session goes back to the quota (finally)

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
        cited = knowledge.cited_chunk_ids(found.values(), verdicts.all_text(verdict))
        verdict_id = await verdicts.save(
            board.databases, chat.messages_db, chat.chat_id, chat.business_id,
            message.message_id, verdict, results, kb_chunk_ids=cited,
        )
        keep_quota = True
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
        yield sse("error", {"code": "board_busy", "detail": _busy_detail(busy.retry_after_s)})
    except (BoardFailedError, LLMError, VerdictOutputError):
        log.warning("board session failed")
        yield sse("error", {"code": "board_failed",
                            "detail": "The board could not finish this answer. Please try again."})
    except (DatabaseUnavailableError, CountersUnavailableError):
        yield sse("error", {"code": "unavailable", "detail": "Service temporarily unavailable."})
    finally:
        if not keep_quota:
            await quotas.refund(board.databases, board.counters, reservation)
        # Saved even when the session failed: the model calls were made (and paid for).
        await usage.record(board.databases, llm, user.user_id, chat.business_id, chat.chat_id,
                           reservation.kind.value)
