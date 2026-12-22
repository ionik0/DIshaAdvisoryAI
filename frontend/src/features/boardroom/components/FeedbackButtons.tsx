"use client";

// Helpful or Wrong under one board answer. A new click replaces the earlier one. After Wrong,
// the founder may add a short note (for example "this GST rate changed last month"); it goes to
// Disha's knowledge base with personal details removed.

import { useState } from "react";

import { errorText } from "@/shared/lib/api";
import { ThumbsDownIcon, ThumbsUpIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { ErrorLine } from "@/shared/ui/Status";
import { Textarea } from "@/shared/ui/textarea";

import { giveFeedback } from "../api";
import type { FeedbackChoice } from "../types";

const MAX_NOTE_CHARS = 500; // the backend refuses longer notes

type Props = {
  chatId: string;
  verdictId: string;
  current: FeedbackChoice | null;
  onSaved: (verdictId: string, choice: FeedbackChoice) => void;
};

export function FeedbackButtons({ chatId, verdictId, current, onSaved }: Props) {
  const [saving, setSaving] = useState(false);
  const [note, setNote] = useState("");
  const [noteSent, setNoteSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function choose(choice: FeedbackChoice, withNote: string | null) {
    setSaving(true);
    setError(null);
    try {
      const saved = await giveFeedback(chatId, verdictId, choice, withNote);
      onSaved(verdictId, saved.feedback);
      if (withNote) {
        setNote("");
        setNoteSent(true);
      }
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mt-6 border-t pt-4">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm text-muted-foreground">Was this answer useful?</span>
        <Button type="button" size="sm" variant={current === "helpful" ? "default" : "outline"}
          aria-pressed={current === "helpful"} disabled={saving}
          onClick={() => choose("helpful", null)}>
          <ThumbsUpIcon aria-hidden="true" />
          Helpful
        </Button>
        <Button type="button" size="sm" variant={current === "wrong" ? "default" : "outline"}
          aria-pressed={current === "wrong"} disabled={saving}
          onClick={() => {
            setNoteSent(false);
            void choose("wrong", null);
          }}>
          <ThumbsDownIcon aria-hidden="true" />
          Wrong
        </Button>
      </div>
      {current === "wrong" && !noteSent && (
        <form className="mt-4 grid max-w-xl gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void choose("wrong", note.trim());
          }}>
          <label className="text-sm" htmlFor={`note-${verdictId}`}>
            What was wrong? Optional ({note.length} of {MAX_NOTE_CHARS} characters)
          </label>
          <Textarea id={`note-${verdictId}`} value={note} rows={3} maxLength={MAX_NOTE_CHARS}
            onChange={(event) => setNote(event.target.value)} disabled={saving} />
          <div>
            <Button type="submit" size="sm" variant="outline"
              disabled={saving || note.trim() === ""}>
              Send note
            </Button>
          </div>
        </form>
      )}
      {noteSent && <p className="mt-3 text-sm text-muted-foreground">Thank you, your note was sent.</p>}
      {error && <ErrorLine text={error} />}
    </div>
  );
}
