"use client";

// On a business page: the boardroom card (who sits on the founder's board, sessions left,
// Start new session) and this business's sessions, grouped by day.

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { getCatalogue } from "@/features/plans";
import { type Allowance, getMyUsage } from "@/features/quotas";
import { errorText } from "@/shared/lib/api";
import { agentName, dateTime, groupByDay, timeOnly } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ArrowRightIcon } from "lucide-react";

import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";

import { listSessions, startSession } from "../api";
import type { Session } from "../types";

export function SessionList({ businessId }: { businessId: string }) {
  const { data, error, loading } = useLoad(
    `sessions:${businessId}`, () => listSessions(businessId),
  );

  return (
    <>
      <BoardroomCard businessId={businessId} />
      <h2>Sessions</h2>
      {loading && !data && <Loading />}
      {error && <ErrorLine text={error} />}
      {data && data.length === 0 && <Muted>No sessions yet. Start one above.</Muted>}
      {data && data.length > 0 && <SessionRows sessions={data} />}
    </>
  );
}

// The sessions line: what is left, any carried over from last month, and Pro's standard models.
function sessionsText(sessions: Allowance): string {
  if (sessions.left === null) return "Sessions: fair use";
  if (sessions.left === 0 && sessions.standard_after) {
    return "Month's sessions used: now on standard models";
  }
  let text = `${sessions.left} of ${sessions.limit} sessions left`;
  if (sessions.carried_over > 0) text += ` (${sessions.carried_over} carried over)`;
  return text;
}

// Who sits on the founder's board (from their plan), sessions left, and Start new session.
function BoardroomCard({ businessId }: { businessId: string }) {
  const usage = useLoad("usage", getMyUsage);
  const catalogue = useLoad("plans", getCatalogue);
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
      router.push(`/sessions/${encodeURIComponent(session.chat_id)}`);
    } catch (err) {
      setStartError(errorText(err));
      setSending(false);
    }
  }

  const plan = catalogue.data?.plans.find((p) => p.id === usage.data?.plan);
  const sessions = usage.data?.allowances.find((a) => a.kind === "board_session");

  return (
    <section className="panel mt-10" aria-label="Boardroom">
      <div className="flex flex-wrap items-baseline justify-between gap-x-8 gap-y-2">
        <h2 className="m-0">{plan ? `${plan.name} boardroom` : "Your boardroom"}</h2>
        {sessions && (
          <p className="num text-sm">
            {sessionsText(sessions)}
            {sessions.refills_at && (
              <span className="text-muted-foreground">, refills {dateTime(sessions.refills_at)}</span>
            )}
          </p>
        )}
      </div>
      {plan && (
        <ul className="flex list-none flex-wrap gap-x-6 gap-y-1 pl-0! text-sm">
          {plan.agents.map((agent) => (
            <li key={agent} className={agent === "strategist" ? "mt-0! font-medium" : "mt-0!"}>
              {agentName(agent)}
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={start} className="flex flex-col gap-3 sm:flex-row">
        <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={80}
          placeholder="Title (optional)" aria-label="Session title (optional)"
          className="bg-background sm:max-w-sm" />
        <Button type="submit" disabled={sending}>
          {sending ? "Starting..." : "Start new session"}
          {!sending && <ArrowRightIcon aria-hidden="true" />}
        </Button>
      </form>
      {startError && <ErrorLine text={startError} />}
      {usage.error && <ErrorLine text={usage.error} />}
    </section>
  );
}

/** Sessions grouped by day (Today, Yesterday, a date), newest first. Also used by All sessions. */
export function SessionRows({ sessions, extra }: {
  sessions: Session[];
  extra?: (session: Session) => string; // for example the business name
}) {
  const groups = groupByDay(sessions, (s) => s.last_active_at);
  return (
    <div className="border-t-2 border-rule">
      {groups.map((group) => (
        <section key={group.day} className="split py-0! first:border-t-0">
          <h3 className="mt-4! mb-0!">{group.day}</h3>
          <ul className="list-none pl-0!">
            {group.items.map((session) => (
              <li key={session.chat_id} className="mt-0! border-b last:border-b-0">
                <Link
                  href={`/sessions/${encodeURIComponent(session.chat_id)}`}
                  data-slot="session-link"
                  className="group flex min-h-14 items-center justify-between gap-4 py-3 transition-colors duration-200 hover:bg-muted/60"
                >
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{session.title}</span>
                    {extra && <span className="block text-sm text-muted-foreground">{extra(session)}</span>}
                  </span>
                  <span className="num flex shrink-0 items-center gap-3 text-sm text-muted-foreground">
                    {timeOnly(session.last_active_at)}
                    <ArrowRightIcon className="size-4 transition-colors duration-200 group-hover:text-foreground"
                      aria-hidden="true" />
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
