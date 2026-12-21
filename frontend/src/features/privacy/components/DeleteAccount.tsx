"use client";

// Delete the founder's account and all their businesses. They type DELETE to confirm.

import { useState } from "react";

import { errorText } from "@/shared/lib/api";
import { ErrorLine } from "@/shared/ui/Status";

import { deleteAccount } from "../api";
import type { DeletionOut } from "../types";

const CONFIRM_WORD = "DELETE";

export function DeleteAccount() {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<DeletionOut | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setDone(await deleteAccount(typed));
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  if (done) return <p role="status">{done.message}</p>;

  return (
    <section>
      <h2>Delete my account</h2>
      <p>
        This hides your account and all your businesses, sessions and facts now. After 30 days
        they are removed for good, together with your sign-in account. Until then, contact Disha
        if it was a mistake.
      </p>
      <form onSubmit={submit}>
        <label>
          Type {CONFIRM_WORD} to confirm
          <input value={typed} onChange={(e) => setTyped(e.target.value)} maxLength={10} />
        </label>
        <button type="submit" disabled={busy || typed !== CONFIRM_WORD}>
          {busy ? "Deleting..." : "Delete my account"}
        </button>
        {error && <ErrorLine text={error} />}
      </form>
    </section>
  );
}
