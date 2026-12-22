import { apiStream } from "@/shared/lib/api";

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
