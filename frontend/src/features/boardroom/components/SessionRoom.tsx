"use client";

// One session: its messages, and the box to ask the board. Earlier board answers are shown in
// the same verdict layout as a new one (verdict, numbers, conditions, tabs). Each board answer
// has Helpful and Wrong buttons, plus Copy and Make a branch; the founder's choices are kept
// here, so the same answer shows the same choice in the list and under the live verdict.

import Link from "next/link";
import { useState } from "react";

import { getSession, type Message, MessageList } from "@/features/sessions";
import { useMarkCurrentBusiness } from "@/shared/lib/currentBusiness";
import { dateTime } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ArrowLeftIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { listAnswers } from "../api";
import type { FeedbackChoice, StoredAnswer } from "../types";
import { AnswerActions } from "./AnswerActions";
import { AskBoard } from "./AskBoard";
import { FeedbackButtons } from "./FeedbackButtons";
import { VerdictView } from "./VerdictView";

export function SessionRoom({ chatId }: { chatId: string }) {
  const { data, error, loading, reload } = useLoad(`session:${chatId}`, () => getSession(chatId));
  const answers = useLoad(`answers:${chatId}`, () => listAnswers(chatId));
  // Choices made on this page since it loaded, by verdict ID; they win over the loaded ones.
  const [chosen, setChosen] = useState<Record<string, FeedbackChoice>>({});
  // The left menu lists this business's sessions while this page is on screen.
  useMarkCurrentBusiness(data ? data.session.business_id : null);

  // Looked up by key, not by scanning the list for every message (CLAUDE.md rule 34).
  const loadedChoice = new Map(answers.data?.map((a) => [a.verdict_id, a.feedback]) ?? []);
  const answerOfMessage = new Map<string, StoredAnswer>(
    answers.data?.map((a) => [a.message_id, a]) ?? [],
  );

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
      <MessageList
        messages={data.messages}
        replace={(message: Message) => {
          // A board answer whose verdict could be read: the full verdict layout.
          const answer = answerOfMessage.get(message.message_id);
          if (!answer?.verdict) return null;
          return (
            <VerdictView
              event={{ verdict: answer.verdict, agents: answer.agents, calculations: answer.calculations }}
              when={dateTime(message.created_at)}
              feedback={buttonsFor(answer.verdict_id, message.content)}
            />
          );
        }}
        footer={(message) => {
          // A board answer shown as text (its verdict could not be read): the buttons only.
          const answer = answerOfMessage.get(message.message_id);
          return answer ? buttonsFor(answer.verdict_id, message.content) : null;
        }}
      />
      <h2>Ask the board</h2>
      <AskBoard chatId={chatId} businessId={data.session.business_id} feedbackFor={buttonsFor}
        // Once the list has the new answer, it shows it there; the live copy steps aside.
        isListed={(messageId) => answerOfMessage.has(messageId)}
        onFinished={() => {
          reload();
          answers.reload(); // the new answer now has its row too
        }} />
    </>
  );
}
