// The messages of one session, oldest first. Text only: React escapes it, so nothing in a
// message (including model output) can run as HTML (CLAUDE.md rule 30).

import type { ReactNode } from "react";

import { dateTime } from "@/shared/lib/format";

import type { Message } from "../types";

type Props = {
  messages: Message[];
  // Shown under a message, for example the Helpful and Wrong buttons under a board answer.
  footer?: (message: Message) => ReactNode;
  // Shown instead of a message when it returns something, for example a board answer in the
  // full verdict layout. Return null to show the message as text.
  replace?: (message: Message) => ReactNode | null;
};

export function MessageList({ messages, footer, replace }: Props) {
  if (messages.length === 0) {
    return <p className="text-sm text-muted-foreground">No messages yet. Ask the board below.</p>;
  }
  return (
    <ol className="mt-10 grid list-none gap-8 pl-0!">
      {messages.map((message) => {
        const replaced = replace?.(message);
        if (replaced) {
          return <li key={message.message_id} className="mt-0!">{replaced}</li>;
        }
        return (
          <li
            key={message.message_id}
            className={
              message.role === "founder"
                ? "mt-0! border-t-2 border-rule pt-4"
                : "mt-0! border-t-2 border-tan bg-band px-5 pt-4 pb-5"
            }
          >
            <div className="eyebrow">
              {message.role === "founder" ? "You" : "Board"}, {dateTime(message.created_at)}
            </div>
            <p className="text-keep mt-2 max-w-3xl leading-relaxed">{message.content}</p>
            {footer?.(message)}
          </li>
        );
      })}
    </ol>
  );
}
