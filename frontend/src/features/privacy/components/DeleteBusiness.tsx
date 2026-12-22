"use client";

// Delete one business. The founder types its name; the backend checks it again.

import Link from "next/link";
import { useState } from "react";

import { errorText } from "@/shared/lib/api";
import { ErrorLine } from "@/shared/ui/Status";

import { deleteBusiness } from "../api";
import type { DeletionOut } from "../types";

export function DeleteBusiness({ businessId }: { businessId: string }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<DeletionOut | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setDone(await deleteBusiness(businessId, name));
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <section>
        <p role="status">{done.message}</p>
        <Link href="/businesses">Back to your businesses</Link>
      </section>
    );
  }

  return (
    <details>
      <summary>Delete this business</summary>
      <form onSubmit={submit}>
        <p>
          This hides the business, its sessions and its facts now, and removes them for good
          after 30 days. Type the business name to confirm.
        </p>
        <label>
          Business name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required />
        </label>
        <button type="submit" disabled={busy || name.trim() === ""}>
          {busy ? "Deleting..." : "Delete business"}
        </button>
        {error && <ErrorLine text={error} />}
      </form>
    </details>
  );
}
