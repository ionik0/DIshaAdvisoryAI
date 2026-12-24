"use client";

// Ask the board one question and watch it work: planning, each agent, the discussion, the answer.

import Link from "next/link";
import { type FormEvent, type ReactNode, useState } from "react";

import { getMyPlan } from "@/features/billing";
import { errorText } from "@/shared/lib/api";
import { agentName } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { CheckIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { Field } from "@/shared/ui/Field";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { ErrorLine } from "@/shared/ui/Status";
import { Textarea } from "@/shared/ui/textarea";

import { askBoard } from "../api";
import type { VerdictEvent } from "../types";
import { VerdictView } from "./VerdictView";

const MAX_QUESTION_CHARS = 2000; // the backend refuses longer questions

const STEP_TEXT: Record<string, string> = {
  reading: "Reading your business and earlier answers",
  planning: "The Strategist is planning who should answer",
  searching: "Searching Disha's knowledge base",
  discussing: "The board is discussing",
  writing: "The Strategist is writing the answer",
};

type Props = {
  chatId: string;
  businessId: string;
  onFinished: () => void;
  // The buttons under an answer (Helpful, Wrong, Copy, Make a branch); `text` is the answer.
  feedbackFor: (verdictId: string, text: string) => ReactNode;
};

export function AskBoard({ chatId, businessId, onFinished, feedbackFor }: Props) {
  const mine = useLoad("my-plan", getMyPlan);
  const tokens = mine.data?.tokens ?? [];
  const [useToken, setUseToken] = useState(""); // empty: a session from the plan
  const [question, setQuestion] = useState("");
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState<string[]>([]);
  const [verdict, setVerdict] = useState<VerdictEvent | null>(null);
  const [clarify, setClarify] = useState<string | null>(null);
  const [newFacts, setNewFacts] = useState(0);
  const [error, setError] = useState<string | null>(null);

  function onEvent(name: string, data: unknown) {
    const event = data as Record<string, unknown>;
    if (name === "status") {
      const step = String(event.step);
      setProgress((lines) => [...lines, STEP_TEXT[step] ?? step]);
    } else if (name === "agent_started") {
      setProgress((lines) => [...lines, `${agentName(String(event.agent))} is working`]);
    } else if (name === "agent_done") {
      const who = agentName(String(event.agent));
      const line = event.ok ? `${who} finished` : `${who} could not answer`;
      setProgress((lines) => [...lines, line]);
    } else if (name === "verdict") {
      setVerdict(data as VerdictEvent);
    } else if (name === "clarify") {
      setClarify(String(event.question));
    } else if (name === "facts") {
      setNewFacts(Array.isArray(event.pending) ? event.pending.length : 0);
    } else if (name === "error") {
      setError(String(event.detail));
    }
  }

  async function submit(formEvent: FormEvent) {
    formEvent.preventDefault();
    setRunning(true);
    setProgress([]);
    setVerdict(null);
    setClarify(null);
    setNewFacts(0);
    setError(null);
    try {
      await askBoard(chatId, question, useToken || null, onEvent);
      setQuestion("");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setRunning(false);
      setUseToken(""); // a token is spent only when chosen for that question
      mine.reload();
      onFinished(); // the question and answer are now saved in the session
    }
  }

  return (
    <>
      <form onSubmit={submit} className="panel">
        <Field label={`Your question (${question.length} of ${MAX_QUESTION_CHARS} characters)`}
          className="max-w-none">
          <Textarea value={question} onChange={(e) => setQuestion(e.target.value)}
            maxLength={MAX_QUESTION_CHARS} rows={5} required disabled={running}
            className="min-h-32 bg-background" />
        </Field>
        <div className="flex flex-wrap items-end gap-4">
          {tokens.length > 0 && (
            <Field label="Use" className="w-full sm:w-72">
              <NativeSelect value={useToken} onChange={(e) => setUseToken(e.target.value)}
                disabled={running} className="bg-background">
                <NativeSelectOption value="">a session from my plan</NativeSelectOption>
                {tokens.map((token) => (
                  <NativeSelectOption key={token.token} value={token.token}>
                    one {token.name} token ({token.left} left)
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </Field>
          )}
          <Button type="submit" disabled={running || question.trim() === ""}>
            {running ? "The board is working..." : "Ask the board"}
          </Button>
        </div>
      </form>

      {progress.length > 0 && (
        <ol className="my-6 list-none border-t pl-0! text-sm" aria-live="polite">
          {progress.map((line, index) => (
            <li key={index} className="mt-0! flex items-center gap-3 border-b py-2">
              <span className="w-6 text-xs tabular-nums text-muted-foreground">
                {String(index + 1).padStart(2, "0")}
              </span>
              <CheckIcon className="size-3.5 text-muted-foreground" aria-hidden="true" />
              {line}
            </li>
          ))}
        </ol>
      )}
      {error && <ErrorLine text={error} />}
      {clarify && (
        <p className="panel">
          <span>
            <strong>The Strategist needs to know more:</strong> {clarify}
          </span>
        </p>
      )}
      {verdict && <VerdictView event={verdict} feedback={feedbackFor(verdict.verdict_id, verdict.verdict.answer)} />}
      {newFacts > 0 && (
        <p>
          The board spotted {newFacts} new fact(s) about your business.{" "}
          <Link href={`/businesses/${businessId}`}>Confirm or reject them</Link> before the board
          uses them.
        </p>
      )}
    </>
  );
}
