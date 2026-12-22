"use client";

// Delete the founder's account and all their businesses. They type DELETE to confirm.

import { useState } from "react";

import { errorText } from "@/shared/lib/api";
import { Button } from "@/shared/ui/button";
import { Field } from "@/shared/ui/Field";
import { Input } from "@/shared/ui/input";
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

  if (done) return <p role="status" className="panel">{done.message}</p>;

  return (
    <section className="max-w-2xl border-t-2 border-destructive pt-6">
      <h2 className="mt-0">Delete my account</h2>
      <p className="text-muted-foreground">
        This hides your account and all your businesses, sessions and facts now. After 30 days
        they are removed for good, together with your sign-in account. Until then, contact Disha
        if it was a mistake.
      </p>
      <form onSubmit={submit} className="mt-6 grid gap-4">
        <Field label={`Type ${CONFIRM_WORD} to confirm`}>
          <Input value={typed} onChange={(e) => setTyped(e.target.value)} maxLength={10} />
        </Field>
        <div>
          <Button type="submit" variant="destructive" disabled={busy || typed !== CONFIRM_WORD}>
            {busy ? "Deleting..." : "Delete my account"}
          </Button>
        </div>
        {error && <ErrorLine text={error} />}
      </form>
    </section>
  );
}
