"use client";

// The Calls queue: founders' requests for an included consultant call (ANSWERS 129). Open ones
// come oldest first, so Disha works through them in order. Disha reaches the founder at their
// sign-in email, then marks the request done (the call stays used) or cancels it (the call goes
// back to the founder's plan). Both ask once more before acting.

import Link from "next/link";
import { useState } from "react";

import { errorText, showDateTime } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

import { cancelCall, listCalls, markDone } from "../api";
import type { CallRow } from "../types";

const PAGE_SIZE = 20; // the backend's page size (app/features/admin/config.py)

const STATUS_TEXT: Record<CallRow["status"], string> = {
  requested: "Waiting",
  done: "Done",
  cancelled: "Cancelled",
};

function who(call: CallRow): string {
  return call.name ?? call.email ?? call.user_id ?? "(account removed)";
}

export function CallsQueue() {
  const [closed, setClosed] = useState(false);
  const [offset, setOffset] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null); // the request being closed
  const { data, error, loading, reload } = useLoad(`${closed}|${offset}`, () => listCalls(closed, offset));

  function showTab(wantClosed: boolean) {
    setClosed(wantClosed);
    setOffset(0);
    setNotice(null);
  }

  async function close(call: CallRow, action: "done" | "cancel") {
    const question =
      action === "done"
        ? `Mark the call with ${who(call)} as done? The call stays used.`
        : `Cancel the request from ${who(call)}? The call goes back to their plan.`;
    if (!window.confirm(question)) return;
    setBusy(call.request_id);
    try {
      if (action === "done") {
        await markDone(call.request_id);
        setNotice(`Marked done: ${who(call)}.`);
      } else {
        await cancelCall(call.request_id);
        setNotice(`Cancelled, and the call was given back: ${who(call)}.`);
      }
      reload();
    } catch (err: unknown) {
      setNotice(errorText(err));
      reload(); // someone else may have closed it meanwhile
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex gap-2">
        <Button type="button" variant={closed ? "outline" : "default"} onClick={() => showTab(false)}>
          Open
        </Button>
        <Button type="button" variant={closed ? "default" : "outline"} onClick={() => showTab(true)}>
          Closed
        </Button>
      </div>

      {notice !== null && (
        <p role="status" className="border-l-2 border-foreground pl-3 text-sm">{notice}</p>
      )}
      {data !== null && !data.names_shown && (
        <Muted>Names and emails are not available right now (Clerk). Open the founder to see them later.</Muted>
      )}
      {error !== null && <ErrorLine text={error} />}
      {loading && data === null && <Loading />}
      {data !== null && data.calls.length === 0 && (
        <Muted>{closed ? "No closed requests yet." : "No requests waiting."}</Muted>
      )}
      {data !== null && data.calls.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Requested</TableHead>
              <TableHead>Founder</TableHead>
              <TableHead>Business</TableHead>
              <TableHead>Note</TableHead>
              <TableHead>Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.calls.map((call) => (
              <TableRow key={call.request_id}>
                <TableCell>{showDateTime(call.created_at)}</TableCell>
                <TableCell>
                  {call.user_id === null ? (
                    who(call)
                  ) : (
                    <Link href={`/founders/${call.user_id}`} className="font-medium hover:underline">
                      {who(call)}
                    </Link>
                  )}
                  <div className="text-xs text-muted-foreground">{call.email ?? "-"}</div>
                </TableCell>
                <TableCell>{call.business_name ?? "-"}</TableCell>
                <TableCell className="max-w-xs whitespace-pre-wrap break-words">{call.note ?? "-"}</TableCell>
                <TableCell>
                  {call.status === "requested" ? (
                    <div className="flex flex-wrap gap-2">
                      <Button type="button" size="sm" disabled={busy !== null}
                        onClick={() => close(call, "done")}>
                        Mark done
                      </Button>
                      <Button type="button" size="sm" variant="outline" disabled={busy !== null}
                        onClick={() => close(call, "cancel")}>
                        Cancel
                      </Button>
                    </div>
                  ) : (
                    <>
                      <Badge variant={call.status === "done" ? "default" : "outline"}>
                        {STATUS_TEXT[call.status]}
                      </Badge>
                      <div className="text-xs text-muted-foreground">{showDateTime(call.closed_at)}</div>
                    </>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}

      {data !== null && (offset > 0 || data.has_more) && (
        <div className="flex items-center gap-3">
          <Button variant="outline" disabled={offset === 0 || loading}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
            Previous
          </Button>
          <span className="text-sm text-muted-foreground">
            {offset + 1} to {offset + data.calls.length}
          </span>
          <Button variant="outline" disabled={!data.has_more || loading}
            onClick={() => setOffset(offset + PAGE_SIZE)}>
            Next
          </Button>
        </div>
      )}
    </div>
  );
}
