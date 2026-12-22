"use client";

// Delete one business. The founder types its name; the backend checks it again.

import Link from "next/link";
import { useState } from "react";

import { errorText } from "@/shared/lib/api";
import { ChevronRightIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { Field } from "@/shared/ui/Field";
import { Input } from "@/shared/ui/input";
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
      <section className="panel mt-16">
        <p role="status">{done.message}</p>
        <Link href="/businesses">Back to your businesses</Link>
      </section>
    );
  }

  return (
    <details className="group mt-16 border-t pt-4">
      <summary className="flex cursor-pointer list-none items-center gap-2 text-xs font-medium uppercase tracking-[0.1em] text-destructive [&::-webkit-details-marker]:hidden">
        <ChevronRightIcon className="size-4 transition-transform duration-200 group-open:rotate-90"
          aria-hidden="true" />
        Delete this business
      </summary>
      <form onSubmit={submit} className="mt-4 grid max-w-2xl gap-4 border-t-2 border-destructive pt-4">
        <p className="text-sm text-muted-foreground">
          This hides the business, its sessions and its facts now, and removes them for good
          after 30 days. Type the business name to confirm.
        </p>
        <Field label="Business name">
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required />
        </Field>
        <div>
          <Button type="submit" variant="destructive" disabled={busy || name.trim() === ""}>
            {busy ? "Deleting..." : "Delete business"}
          </Button>
        </div>
        {error && <ErrorLine text={error} />}
      </form>
    </details>
  );
}
