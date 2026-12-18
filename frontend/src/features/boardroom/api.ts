import { apiStream } from "@/shared/lib/api";

/** Ask the board one question. `onEvent` gets each streamed event in order. */
export function askBoard(
  chatId: string,
  question: string,
  onEvent: (name: string, data: unknown) => void,
): Promise<void> {
  return apiStream(`/api/sessions/${encodeURIComponent(chatId)}/ask`, { question }, onEvent);
}
