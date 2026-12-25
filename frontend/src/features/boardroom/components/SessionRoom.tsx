"use client";

// One session: its messages, and the box to ask the board. Each board answer has Helpful and
// Wrong buttons, plus Copy and Make a branch; the founder's choices are kept here, so the same
// answer shows the same choice in the list and under the live verdict.

import Link from "next/link";
import { useState } from "react";

import { getSession, MessageList } from "@/features/sessions";
import { useMarkCurrentBusiness } from "@/shared/lib/currentBusiness";
import { useLoad } from "@/shared/lib/useLoad";
import { ArrowLeftIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { listAnswerFeedback } from "../api";
import type { FeedbackChoice } from "../types";
import { AnswerActions } from "./AnswerActions";
import { AskBoard } from "./AskBoard";
import { FeedbackButtons } from "./FeedbackButtons";

export function SessionRoom({ chatId }: { chatId: string }) {
  const { data, error, loading, reload } = useLoad(`session:${chatId}`, () => getSession(chatId));
  const answers = useLoad(`answers:${chatId}`, () => listAnswerFeedback(chatId));
  // Choices made on this page since it loaded, by verdict ID; they win over the loaded ones.
  const [chosen, setChosen] = useState<Record<string, FeedbackChoice>>({});
  // The left menu lists this business's sessions while this page is on screen.
  useMarkCurrentBusiness(data ? data.session.business_id : null);

  // Looked up by key, not by scanning the list for every message (CLAUDE.md rule 34).
  const loadedChoice = new Map(answers.data?.map((a) => [a.verdict_id, a.feedback]) ?? []);
  const verdictOfMessage = new Map(answers.data?.map((a) => [a.message_id, a.verdict_id]) ?? []);

  function choiceOf(verdictId: string): FeedbackChoice | null {
    return chosen[verdictId] ?? loadedChoice.get(verdictId) ?? null;
  }

  function buttonsFor(verdictId: string, text: string) {
    return (
      <>
        <FeedbackButtons chatId={chatId} verdictId={verdictId} current={choiceOf(verdictId)}
          onSaved={(id, choice) => setChosen((old) => ({ ...old, [id]: choice }))} />
        <AnswerActions chatId={chatId} verdictId={verdictId} text={text} />
      </>
    );
  }

  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;

  return (
    <>
      <Button asChild variant="ghost" size="sm" className="-ml-3 mb-8">
        <Link href={`/businesses/${data.session.business_id}`}>
          <ArrowLeftIcon aria-hidden="true" />
          Back to the business
        </Link>
      </Button>
      <p className="eyebrow mb-4">Session</p>
      <h1 className="mb-0 text-4xl md:text-5xl">{data.session.title}</h1>
      <MessageList messages={data.messages} footer={(message) => {
        const verdictId = verdictOfMessage.get(message.message_id);
        return verdictId ? buttonsFor(verdictId, message.content) : null;
      }} />
      <h2>Ask the board</h2>
      <AskBoard chatId={chatId} businessId={data.session.business_id} feedbackFor={buttonsFor}
        onFinished={() => {
          reload();
          answers.reload(); // the new answer now has its row too
        }} />
    </>
  );
}
