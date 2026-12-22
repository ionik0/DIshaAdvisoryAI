"use client";

// The sessions of one business, and a button to start a new one.

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { errorText } from "@/shared/lib/api";
import { dateTime } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ArrowRightIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";

import { listSessions, startSession } from "../api";

export function SessionList({ businessId }: { businessId: string }) {
  const { data, error, loading } = useLoad(
    `sessions:${businessId}`, () => listSessions(businessId),
  );
  const router = useRouter();
  const [title, setTitle] = useState("");
  const [startError, setStartError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function start(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setStartError(null);
    try {
      const session = await startSession(businessId, title);
      router.push(`/sessions/${session.chat_id}`);
    } catch (err) {
      setStartError(errorText(err));
      setSending(false);
    }
  }

  return (
    <>
      <h2>Sessions</h2>
      <form onSubmit={start} className="flex max-w-xl flex-col gap-3 sm:flex-row">
        <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={80}
          placeholder="Title (optional)" aria-label="Session title (optional)" />
        <Button type="submit" disabled={sending}>Start a new session</Button>
      </form>
      {startError && <ErrorLine text={startError} />}
      {loading && !data && <Loading />}
      {error && <ErrorLine text={error} />}
      {data && data.length === 0 && <div className="mt-6"><Muted>No sessions yet.</Muted></div>}
      {data && data.length > 0 && (
        <ul className="mt-6 list-none border-t-2 border-rule pl-0!">
          {data.map((session) => (
            <li key={session.chat_id} className="mt-0! border-b">
              <Link
                href={`/sessions/${session.chat_id}`}
                data-slot="session-link"
                className="group flex items-center justify-between gap-4 py-4 transition-colors duration-200 hover:bg-muted/60"
              >
                <span className="font-medium">{session.title}</span>
                <span className="flex items-center gap-3 text-sm text-muted-foreground">
                  {dateTime(session.last_active_at)}
                  <ArrowRightIcon className="size-4 transition-colors duration-200 group-hover:text-foreground"
                    aria-hidden="true" />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
