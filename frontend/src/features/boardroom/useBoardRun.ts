"use client";

// One question to the board while its answer streams in. The session page shares this state
// between the question box, the live turn under the earlier messages, and the board's mascots.

import { useState } from "react";

import { errorText } from "@/shared/lib/api";

import { askBoard } from "./api";
import type { AgentState } from "./components/BoardProgress";
import type { VerdictEvent } from "./types";

export type BoardRun = {
  askId: number; // 0 until the first question; goes up by one with each question
  question: string; // the question being answered, as sent
  askedAt: string; // when the founder pressed Ask the board (ISO time)
  step: string; // empty: nothing asked yet on this page
  agents: Record<string, AgentState>; // executives the Strategist picked, in the order they started
  verdict: VerdictEvent | null;
  clarify: string | null; // the Strategist's question back to the founder
  newFacts: number;
  standard: boolean; // Pro after the month's sessions: this one runs on standard models
  error: string | null;
  running: boolean;
};

const NOTHING_ASKED: BoardRun = {
  askId: 0,
  question: "",
  askedAt: "",
  step: "",
  agents: {},
  verdict: null,
  clarify: null,
  newFacts: 0,
  standard: false,
  error: null,
  running: false,
};

export function useBoardRun(chatId: string) {
  const [run, setRun] = useState<BoardRun>(NOTHING_ASKED);

  function onEvent(name: string, data: unknown) {
    const event = data as Record<string, unknown>;
    if (name === "status") {
      // Only the exact value counts; anything else in the event is ignored.
      const standard = event.models === "standard";
      setRun((old) => ({ ...old, step: String(event.step), standard: old.standard || standard }));
    } else if (name === "agent_started") {
      const role = String(event.agent);
      // The first round has no status event of its own: the first agent starting begins it.
      setRun((old) => ({
        ...old,
        step: old.step === "discussing" ? old.step : "agents",
        agents: { ...old.agents, [role]: "working" },
      }));
    } else if (name === "agent_done") {
      const role = String(event.agent);
      setRun((old) => ({ ...old, agents: { ...old.agents, [role]: event.ok ? "done" : "failed" } }));
    } else if (name === "verdict") {
      setRun((old) => ({ ...old, step: "done", verdict: data as VerdictEvent }));
    } else if (name === "clarify") {
      setRun((old) => ({ ...old, step: "clarify", clarify: String(event.question) }));
    } else if (name === "facts") {
      const count = Array.isArray(event.pending) ? event.pending.length : 0;
      setRun((old) => ({ ...old, newFacts: count }));
    } else if (name === "error") {
      setRun((old) => ({ ...old, error: String(event.detail) }));
    }
  }

  // Sends the question and follows the stream. Returns true when it ended without an error.
  async function ask(question: string, token: string | null): Promise<boolean> {
    setRun((old) => ({
      ...NOTHING_ASKED,
      askId: old.askId + 1,
      question,
      askedAt: new Date().toISOString(),
      step: "reading",
      running: true,
    }));
    let ok = true;
    try {
      await askBoard(chatId, question, token, onEvent);
    } catch (err) {
      ok = false;
      setRun((old) => ({ ...old, error: errorText(err) }));
    }
    setRun((old) => ({ ...old, running: false }));
    return ok;
  }

  return { run, ask };
}
