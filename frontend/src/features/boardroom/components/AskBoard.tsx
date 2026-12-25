"use client";

// Ask the board one question and watch it work: planning, each agent, the discussion, the answer.

import Link from "next/link";
import { type FormEvent, type ReactNode, useState } from "react";

import { getMyPlan } from "@/features/billing";
import { errorText } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { ArrowRightIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { Field } from "@/shared/ui/Field";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { ErrorLine } from "@/shared/ui/Status";
import { Textarea } from "@/shared/ui/textarea";

import { askBoard } from "../api";
import type { VerdictEvent } from "../types";
import { type AgentState, BoardProgress } from "./BoardProgress";
import { VerdictView } from "./VerdictView";

const MAX_QUESTION_CHARS = 2000; // the backend refuses longer questions

type Props = {
  chatId: string;
  businessId: string;
  onFinished: () => void;
  // The buttons under an answer (Helpful, Wrong, Copy, Make a branch); `text` is the answer.
  feedbackFor: (verdictId: string, text: string) => ReactNode;
  // True once the session's message list shows this answer (after it reloads), so the live
  // verdict is not shown twice.
  isListed: (messageId: string) => boolean;
};

export function AskBoard({ chatId, businessId, onFinished, feedbackFor, isListed }: Props) {
  const mine = useLoad("my-plan", getMyPlan);
  const tokens = mine.data?.tokens ?? [];
  const [useToken, setUseToken] = useState(""); // empty: a session from the plan
  const [question, setQuestion] = useState("");
  const [running, setRunning] = useState(false);
  const [step, setStep] = useState(""); // empty: nothing asked yet on this page
  const [agentStates, setAgentStates] = useState<Record<string, AgentState>>({});
  const [verdict, setVerdict] = useState<VerdictEvent | null>(null);
  const [clarify, setClarify] = useState<string | null>(null);
  const [newFacts, setNewFacts] = useState(0);
  const [error, setError] = useState<string | null>(null);

  function onEvent(name: string, data: unknown) {
    const event = data as Record<string, unknown>;
    if (name === "status") {
      setStep(String(event.step));
    } else if (name === "agent_started") {
      const role = String(event.agent);
      // The first round has no status event of its own: the first agent starting begins it.
      setStep((old) => (old === "discussing" ? old : "agents"));
      setAgentStates((old) => ({ ...old, [role]: "working" }));
    } else if (name === "agent_done") {
      const role = String(event.agent);
      setAgentStates((old) => ({ ...old, [role]: event.ok ? "done" : "failed" }));
    } else if (name === "verdict") {
      setStep("done");
      setVerdict(data as VerdictEvent);
    } else if (name === "clarify") {
      setStep("clarify");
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
    setStep("reading");
    setAgentStates({});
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
        <Field label="Your question" className="max-w-none">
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
          <p className="num ml-auto self-center text-sm text-muted-foreground">
            {question.length} of {MAX_QUESTION_CHARS} characters
          </p>
          <Button type="submit" disabled={running || question.trim() === ""}>
            {running ? "The board is working..." : "Ask the board"}
            {!running && <ArrowRightIcon aria-hidden="true" />}
          </Button>
        </div>
      </form>

      {step && <BoardProgress step={step} agents={agentStates} running={running} />}
      {error && <ErrorLine text={error} />}
      {clarify && (
        <p className="panel">
          <span>
            <strong>The Strategist needs to know more:</strong> {clarify}
          </span>
        </p>
      )}
      {verdict && !isListed(verdict.message_id) && (
        <VerdictView event={verdict} feedback={feedbackFor(verdict.verdict_id, verdict.verdict.answer)} />
      )}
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
