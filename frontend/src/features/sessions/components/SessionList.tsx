"use client";

// The sessions of one business, and a button to start a new one.

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { errorText } from "@/shared/lib/api";
import { dateTime } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading } from "@/shared/ui/Status";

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
      <form onSubmit={start} className="inline">
        <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={80}
          placeholder="Title (optional)" />
        <button type="submit" disabled={sending}>Start a new session</button>
      </form>
      {startError && <ErrorLine text={startError} />}
      {loading && !data && <Loading />}
      {error && <ErrorLine text={error} />}
      {data && data.length === 0 && <p className="muted">No sessions yet.</p>}
      <ul>
        {data?.map((session) => (
          <li key={session.chat_id}>
            <Link href={`/sessions/${session.chat_id}`}>{session.title}</Link>{" "}
            <span className="muted">{dateTime(session.last_active_at)}</span>
          </li>
        ))}
      </ul>
    </>
  );
}
