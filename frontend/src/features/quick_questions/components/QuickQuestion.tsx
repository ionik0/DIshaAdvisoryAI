"use client";

// A short question answered by Disha's knowledge base instead of the full board. Each one uses
// one quick task from the plan (given back when no checked answer came). Answers are not saved,
// so the latest one is shown only until the page is left.

import { useState } from "react";

import { errorText } from "@/shared/lib/api";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import { Textarea } from "@/shared/ui/textarea";

import { askQuickQuestion } from "../api";
import type { QuickAnswer } from "../types";

const MAX_QUESTION_CHARS = 2000; // the backend refuses longer questions

export function QuickQuestion({ businessId }: { businessId: string }) {
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState<QuickAnswer | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function ask() {
    setAsking(true);
    setError(null);
    setAnswer(null);
    try {
      setAnswer(await askQuickQuestion(businessId, question.trim()));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setAsking(false);
    }
  }

  return (
    <>
      <h2>Quick question</h2>
      <Muted>
        A short question answered from Disha&apos;s knowledge base, without the full board. Uses
        one quick task from your plan.
      </Muted>
      <form className="mt-3 grid max-w-2xl gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void ask();
        }}>
        <label className="text-sm" htmlFor={`quick-${businessId}`}>
          Your question ({question.length} of {MAX_QUESTION_CHARS} characters)
        </label>
        <Textarea id={`quick-${businessId}`} value={question} rows={3}
          maxLength={MAX_QUESTION_CHARS} disabled={asking}
          onChange={(event) => setQuestion(event.target.value)} />
        <div>
          <Button type="submit" size="sm" disabled={asking || question.trim() === ""}>
            Ask
          </Button>
        </div>
      </form>
      {asking && <Loading text="Looking it up..." />}
      {error && <ErrorLine text={error} />}
      {answer && <AnswerView answer={answer} />}
    </>
  );
}

function AnswerView({ answer }: { answer: QuickAnswer }) {
  return (
    <div className="panel mt-4 max-w-2xl">
      {answer.kind === "general" && <Badge variant="outline">General guidance</Badge>}
      {/* Shown as plain text: React escapes it, so nothing in it can run as code. */}
      <p className="mt-2 whitespace-pre-line">{answer.answer}</p>
      {answer.citations.length > 0 && (
        <>
          <h3 className="mt-4 text-sm font-medium">Sources</h3>
          <ul className="mt-1 text-sm">
            {answer.citations.map((citation) => (
              <li key={citation.label}>
                {citation.url ? (
                  <a href={citation.url} target="_blank" rel="noopener noreferrer"
                    className="underline">
                    {citation.label}
                  </a>
                ) : (
                  citation.label
                )}
                {citation.name && <span className="text-muted-foreground"> {citation.name}</span>}
              </li>
            ))}
          </ul>
        </>
      )}
      {answer.kind === "fixed" && (
        <Muted>This did not use a quick task. Try asking in a different way.</Muted>
      )}
    </div>
  );
}
