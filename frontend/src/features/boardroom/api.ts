import { apiGet, apiPost, apiStream } from "@/shared/lib/api";

import type { Session } from "@/features/sessions";

import type { AnswerFeedback, FeedbackChoice, FeedbackSaved } from "./types";

/** Ask the board one question. `onEvent` gets each streamed event in order. */
export function askBoard(
  chatId: string,
  question: string,
  useToken: string | null, // spend this token instead of a session from the plan
  onEvent: (name: string, data: unknown) => void,
): Promise<void> {
  const body = { question, use_token: useToken };
  return apiStream(`/api/sessions/${encodeURIComponent(chatId)}/ask`, body, onEvent);
}

function verdictsPath(chatId: string): string {
  return `/api/sessions/${encodeURIComponent(chatId)}/verdicts`;
}

/** The answers of a session, each with the founder's Helpful or Wrong (newest first). */
export function listAnswerFeedback(chatId: string): Promise<AnswerFeedback[]> {
  return apiGet<AnswerFeedback[]>(verdictsPath(chatId));
}

/** Mark one answer Helpful or Wrong, with an optional note (up to 500 characters). */
export function giveFeedback(
  chatId: string,
  verdictId: string,
  verdict: FeedbackChoice,
  note: string | null,
): Promise<FeedbackSaved> {
  const body = note ? { verdict, note } : { verdict };
  return apiPost<FeedbackSaved>(`${verdictsPath(chatId)}/${encodeURIComponent(verdictId)}/feedback`, body);
}

/** A new session with this session's messages up to and including one answer. */
export function branchFromAnswer(chatId: string, verdictId: string): Promise<Session> {
  return apiPost<Session>(`${verdictsPath(chatId)}/${encodeURIComponent(verdictId)}/branch`, {});
}
