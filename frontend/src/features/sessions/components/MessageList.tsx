// The messages of one session, oldest first. Text only: React escapes it, so nothing in a
// message (including model output) can run as HTML (CLAUDE.md rule 30).

import { dateTime } from "@/shared/lib/format";

import type { Message } from "../types";

export function MessageList({ messages }: { messages: Message[] }) {
  if (messages.length === 0) return <p className="muted">No messages yet. Ask the board below.</p>;
  return (
    <ol className="messages">
      {messages.map((message) => (
        <li key={message.message_id} className={message.role}>
          <div className="muted">
            {message.role === "founder" ? "You" : "Board"}, {dateTime(message.created_at)}
          </div>
          <p className="text">{message.content}</p>
        </li>
      ))}
    </ol>
  );
}
