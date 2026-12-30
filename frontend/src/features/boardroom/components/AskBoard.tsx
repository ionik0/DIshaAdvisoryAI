"use client";

// The box to ask the board one question. What the board does with it (progress, verdict) is
// shown by LiveTurn, under the earlier messages, so the page does not jump when it is saved.

import { type FormEvent, useState } from "react";

import type { TokensLeft } from "@/features/billing";
import { ArrowRightIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { Field } from "@/shared/ui/Field";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { Textarea } from "@/shared/ui/textarea";

const MAX_QUESTION_CHARS = 2000; // the backend refuses longer questions

type Props = {
  tokens: TokensLeft[]; // the founder's unused tokens, to spend on this question instead of the plan
  running: boolean; // the board is answering a question now
  // Sends the question; resolves to true when the board answered without an error.
  onAsk: (question: string, token: string | null) => Promise<boolean>;
};

export function AskBoard({ tokens, running, onAsk }: Props) {
  const [useToken, setUseToken] = useState(""); // empty: a session from the plan
  const [question, setQuestion] = useState("");

  async function submit(formEvent: FormEvent) {
    formEvent.preventDefault();
    const ok = await onAsk(question, useToken || null);
    if (ok) setQuestion(""); // after an error the question stays, so it can be sent again
    setUseToken(""); // a token is spent only when chosen for that question
  }

  return (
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
  );
}
