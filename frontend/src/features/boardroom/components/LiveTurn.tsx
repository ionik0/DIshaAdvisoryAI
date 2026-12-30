// The question being answered now, shown right after the earlier messages and laid out exactly
// like them, so when the saved copy replaces it after the page reloads its messages, nothing on
// screen moves. The progress rows step aside once the verdict arrives, as the answer takes their place.

import Link from "next/link";
import type { ReactNode } from "react";

import { dateTime } from "@/shared/lib/format";

import { ErrorLine } from "@/shared/ui/Status";

import type { BoardRun } from "../useBoardRun";
import { BoardProgress } from "./BoardProgress";
import { VerdictView } from "./VerdictView";

type Props = {
  run: BoardRun;
  businessId: string;
  showQuestion: boolean; // false once the reloaded message list shows the question
  showAnswer: boolean; // false once the reloaded message list shows the answer
  feedback: (verdictId: string, text: string) => ReactNode;
};

export function LiveTurn({ run, businessId, showQuestion, showAnswer, feedback }: Props) {
  const when = dateTime(run.askedAt);
  return (
    <div className="grid gap-8">
      {showQuestion && (
        // Same look as a founder message in MessageList.
        <div className="border-t-2 border-rule pt-4">
          <div className="eyebrow">You, {when}</div>
          <p className="text-keep mt-2 max-w-3xl leading-relaxed">{run.question}</p>
        </div>
      )}
      {showAnswer && run.standard && (
        <p className="text-sm text-muted-foreground">
          You have used this month&apos;s board sessions, so this one runs on standard models.
          They refill on your next plan month.
        </p>
      )}
      {showAnswer && !run.verdict && !run.clarify && (
        <BoardProgress step={run.step} agents={run.agents} running={run.running} />
      )}
      {showAnswer && run.clarify && (
        // Same look as a board message in MessageList.
        <div className="border-t-2 border-tan bg-band px-5 pt-4 pb-5">
          <div className="eyebrow">Board, {when}</div>
          <p className="text-keep mt-2 max-w-3xl leading-relaxed">{run.clarify}</p>
        </div>
      )}
      {showAnswer && run.verdict && (
        <VerdictView event={run.verdict} when={when}
          feedback={feedback(run.verdict.verdict_id, run.verdict.verdict.answer)} />
      )}
      {run.error && <ErrorLine text={run.error} />}
      {run.newFacts > 0 && (
        <p>
          The board spotted {run.newFacts} new fact(s) about your business.{" "}
          <Link href={`/businesses/${businessId}`}>Confirm or reject them</Link> before the board
          uses them.
        </p>
      )}
    </div>
  );
}
