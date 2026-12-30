"use client";

// The Deletions page (ANSWERS 131): businesses and accounts founders deleted. Each waits 30 days,
// hidden, before the deletion job removes it for good. Inside the 30 days Disha can restore it
// when the founder asks. Rows past 30 days have no Restore button: the next run removes them.
// Restore asks once more before acting. Nothing on this page can delete anything.

import Link from "next/link";
import { useState } from "react";

import { errorText, showDateTime, showDay } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { Button } from "@/shared/ui/button";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

import { listDeletions, restoreAccount, restoreBusiness } from "../api";
import type { DeletionRow } from "../types";

const PAGE_SIZE = 20; // the backend's page size (app/features/admin/config.py)

function who(row: DeletionRow): string {
  return row.name ?? row.email ?? row.user_id;
}

function rowKey(row: DeletionRow): string {
  return row.business_id ?? row.user_id;
}

function restoreQuestion(row: DeletionRow): string {
  if (row.kind === "business") {
    return `Restore the business "${row.business_name ?? row.business_id}" of ${who(row)}? Only do this if the founder asked.`;
  }
  return (
    `Restore the account of ${who(row)} and the ${row.businesses} businesses deleted with it? ` +
    "Only do this if the founder asked. Autopay stays off: they start it again themselves."
  );
}

export function DeletionsList() {
  const [accounts, setAccounts] = useState(true);
  const [offset, setOffset] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null); // the row being restored
  const { data, error, loading, reload } = useLoad(`${accounts}|${offset}`, () => listDeletions(accounts, offset));

  function showTab(wantAccounts: boolean) {
    setAccounts(wantAccounts);
    setOffset(0);
    setNotice(null);
  }

  async function restore(row: DeletionRow) {
    if (!window.confirm(restoreQuestion(row))) return;
    setBusy(rowKey(row));
    try {
      const result =
        row.kind === "business" && row.business_id !== null
          ? await restoreBusiness(row.business_id)
          : await restoreAccount(row.user_id);
      setNotice(result.restored ? `${result.message} (${who(row)})` : `Not restored: ${result.message}`);
      reload();
    } catch (err: unknown) {
      setNotice(errorText(err));
      reload();
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-6">
      <Muted>
        A founder&apos;s deleted business or account stays hidden for 30 days, then the deletion job removes it
        for good. Restore it only when the founder asks, inside the 30 days.
      </Muted>
      <div className="flex gap-2">
        <Button type="button" variant={accounts ? "default" : "outline"} onClick={() => showTab(true)}>
          Accounts
        </Button>
        <Button type="button" variant={accounts ? "outline" : "default"} onClick={() => showTab(false)}>
          Businesses
        </Button>
      </div>

      {notice !== null && (
        <p role="status" className="border-l-2 border-foreground pl-3 text-sm">{notice}</p>
      )}
      {data !== null && !data.names_shown && (
        <Muted>Names and emails are not available right now (Clerk).</Muted>
      )}
      {error !== null && <ErrorLine text={error} />}
      {loading && data === null && <Loading />}
      {data !== null && data.deletions.length === 0 && (
        <Muted>{accounts ? "No deleted accounts waiting." : "No deleted businesses waiting."}</Muted>
      )}
      {data !== null && data.deletions.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Founder</TableHead>
              <TableHead>{accounts ? "Businesses with it" : "Business"}</TableHead>
              <TableHead>Deleted</TableHead>
              <TableHead>Removed after</TableHead>
              <TableHead>Restore</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.deletions.map((row) => (
              <TableRow key={rowKey(row)}>
                <TableCell>
                  <Link href={`/founders/${row.user_id}`} className="font-medium hover:underline">
                    {who(row)}
                  </Link>
                  <div className="text-xs text-muted-foreground">{row.email ?? "-"}</div>
                </TableCell>
                <TableCell>{row.kind === "account" ? row.businesses : (row.business_name ?? "-")}</TableCell>
                <TableCell>{showDateTime(row.deleted_at)}</TableCell>
                <TableCell>{showDay(row.removed_after)}</TableCell>
                <TableCell>
                  {row.can_restore ? (
                    <Button type="button" size="sm" variant="outline" disabled={busy !== null}
                      onClick={() => restore(row)}>
                      Restore
                    </Button>
                  ) : (
                    <span className="text-sm text-muted-foreground">Removed at the next run</span>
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
            {offset + 1} to {offset + data.deletions.length}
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
