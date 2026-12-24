"use client";

// Copy and Make a branch under one board answer. Copy puts the answer's text on the clipboard
// (nothing is sent). Make a branch starts a new session with this session's messages up to and
// including this answer, then opens it; it uses no session from the plan.

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { errorText } from "@/shared/lib/api";
import { CheckIcon, CopyIcon, GitBranchIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { ErrorLine } from "@/shared/ui/Status";

import { branchFromAnswer } from "../api";

const COPIED_FOR_MS = 2000;

type Props = { chatId: string; verdictId: string; text: string };

export function AnswerActions({ chatId, verdictId, text }: Props) {
  const router = useRouter();
  const [copied, setCopied] = useState(false);
  const [branching, setBranching] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), COPIED_FOR_MS);
    return () => clearTimeout(timer);
  }, [copied]);

  async function copy() {
    setError(null);
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setError("Could not copy. Select the text and copy it instead.");
    }
  }

  async function branch() {
    setError(null);
    setBranching(true);
    try {
      const session = await branchFromAnswer(chatId, verdictId);
      router.push(`/sessions/${encodeURIComponent(session.chat_id)}`);
    } catch (err) {
      setError(errorText(err));
      setBranching(false);
    }
  }

  return (
    <div className="mt-3">
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" size="sm" variant="outline" onClick={() => void copy()}>
          {copied ? <CheckIcon aria-hidden="true" /> : <CopyIcon aria-hidden="true" />}
          {copied ? "Copied" : "Copy"}
        </Button>
        <Button type="button" size="sm" variant="outline" disabled={branching}
          title="Start a new session from this answer, to try another direction"
          onClick={() => void branch()}>
          <GitBranchIcon aria-hidden="true" />
          {branching ? "Making a branch..." : "Make a branch"}
        </Button>
      </div>
      {error && <ErrorLine text={error} />}
    </div>
  );
}
