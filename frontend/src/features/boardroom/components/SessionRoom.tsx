"use client";

// One session: its messages, the question being answered now, and the box to ask the board.
// Earlier board answers are shown in the same verdict layout as a new one (verdict, numbers,
// conditions, tabs). Each board answer has Helpful and Wrong buttons, plus Copy and Make a
// branch; the founder's choices are kept here, so the same answer shows the same choice in the
// list and under the live verdict.
//
// The view stays still while the board answers, as in other chat apps: on Ask, the question
// is added after the earlier messages and scrolled once to the top of the screen; the answer
// then grows under it without moving the page. When the board is done the messages reload and
// the saved copy takes the live copy's place in the same spot.

import Link from "next/link";
import { useLayoutEffect, useRef, useState } from "react";

import { getMyPlan } from "@/features/billing";
import { getCatalogue } from "@/features/plans";
import { getSession, type Message, MessageList } from "@/features/sessions";
import { useMarkCurrentBusiness } from "@/shared/lib/currentBusiness";
import { dateTime } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ArrowLeftIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { listAnswers } from "../api";
import type { FeedbackChoice, StoredAnswer } from "../types";
import { useBoardRun } from "../useBoardRun";
import { AnswerActions } from "./AnswerActions";
import { AskBoard } from "./AskBoard";
import { BoardParty } from "./BoardParty";
import { FeedbackButtons } from "./FeedbackButtons";
import { LiveTurn } from "./LiveTurn";
import { VerdictView } from "./VerdictView";

// The sticky top bar is 3.5rem high; the question stops a little below it.
const TOP_GAP_PX = 80;

export function SessionRoom({ chatId }: { chatId: string }) {
  const { data, error, loading, reload } = useLoad(`session:${chatId}`, () => getSession(chatId));
  const answers = useLoad(`answers:${chatId}`, () => listAnswers(chatId));
  const mine = useLoad("my-plan", getMyPlan);
  const catalogue = useLoad("plans", getCatalogue);
  const { run, ask } = useBoardRun(chatId);
  // Choices made on this page since it loaded, by verdict ID; they win over the loaded ones.
  const [chosen, setChosen] = useState<Record<string, FeedbackChoice>>({});
  // How many messages the session had when the current question was asked.
  const [countAtAsk, setCountAtAsk] = useState(0);
  // Keeps the page tall enough that the new question can sit at the top of the screen, and
  // stays the same when the saved copy replaces the live one, so the page does not jump.
  const [minHeight, setMinHeight] = useState<number | undefined>(undefined);
  const conversationRef = useRef<HTMLDivElement>(null);
  const liveRef = useRef<HTMLDivElement>(null);
  // The left menu lists this business's sessions while this page is on screen.
  useMarkCurrentBusiness(data ? data.session.business_id : null);

  // On each new question: make room under it, then scroll it to the top once.
  useLayoutEffect(() => {
    const conversation = conversationRef.current;
    const live = liveRef.current;
    if (run.askId === 0 || !conversation || !live) return;
    const top = live.getBoundingClientRect().top - conversation.getBoundingClientRect().top;
    setMinHeight(top + window.innerHeight - TOP_GAP_PX);
    // Smooth unless the founder asked for less motion (globals.css also stops animations then).
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    requestAnimationFrame(() => live.scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" }));
  }, [run.askId]);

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

  async function onAsk(question: string, token: string | null): Promise<boolean> {
    setCountAtAsk(data ? data.messages.length : 0);
    const ok = await ask(question, token);
    // The question and answer are now saved in the session; the plan's usage changed too.
    reload();
    answers.reload();
    mine.reload();
    return ok;
  }

  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;

  // Has the reloaded session caught up with the live turn?
  const asked = run.askId > 0;
  const liveVerdictId = run.verdict ? run.verdict.message_id : null;
  const questionListed = asked && !run.running && data.messages.length > countAtAsk;
  const answerListed = asked && !run.running && (
    liveVerdictId !== null
      ? answerOfMessage.has(liveVerdictId) // its verdict layout is ready, not only its text
      : run.clarify !== null && data.messages.length > countAtAsk + 1
  );
  // Until its verdict layout has loaded, the new answer stays in the live turn only, so it is
  // never shown twice or first as plain text.
  const messages = data.messages.filter(
    (m) => answerListed || m.message_id !== liveVerdictId,
  );
  const plan = catalogue.data?.plans.find((p) => p.id === mine.data?.plan);

  return (
    <>
      <Button asChild variant="ghost" size="sm" className="-ml-3 mb-8">
        <Link href={`/businesses/${data.session.business_id}`}>
          <ArrowLeftIcon aria-hidden="true" />
          Back to the business
        </Link>
      </Button>
      <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-6">
        <div className="min-w-0">
          <p className="eyebrow mb-4">Session</p>
          <h1 className="mb-0 text-4xl md:text-5xl">{data.session.title}</h1>
        </div>
        {plan && (
          <BoardParty members={plan.agents} step={run.step} agents={run.agents} running={run.running} />
        )}
      </div>

      <div ref={conversationRef} style={{ minHeight }}>
        {/* With no messages yet and a question asked, the live turn takes the list's place. */}
        {(messages.length > 0 || !asked) && (
          <MessageList
            messages={messages}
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
        )}
        {asked && (
          // The gap matches the list's own gap (or its top margin when the list is empty).
          <div ref={liveRef} className={`scroll-mt-20 ${messages.length > 0 ? "mt-8" : "mt-10"}`}>
            <LiveTurn run={run} businessId={data.session.business_id} feedback={buttonsFor}
              showQuestion={!questionListed} showAnswer={!answerListed} />
          </div>
        )}
      </div>

      <h2>Ask the board</h2>
      <AskBoard tokens={mine.data?.tokens ?? []} running={run.running} onAsk={onAsk} />
    </>
  );
}
