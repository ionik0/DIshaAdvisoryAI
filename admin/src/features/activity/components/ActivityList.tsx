"use client";

// Which admin did what, and when. Search text is never stored, only that a search happened.

import Link from "next/link";

import { showDateTime } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

import { listActivity } from "../api";
import type { Activity } from "../types";

const ACTION_TEXT: Record<Activity["action"], string> = {
  listed_founders: "Opened the founders list",
  searched_founders: "Searched founders",
  viewed_founder: "Opened a founder's page",
  checked_payment: "Checked a payment with Razorpay",
  marked_call_done: "Marked a call request done",
  cancelled_call: "Cancelled a call request (call given back)",
  restored_business: "Restored a deleted business",
  restored_account: "Restored a deleted account",
};

export function ActivityList() {
  const { data, error, loading } = useLoad("activity", listActivity);
  if (loading && data === null) return <Loading />;
  if (error !== null) return <ErrorLine text={error} />;
  if (data === null) return null;
  if (data.length === 0) return <Muted>Nothing yet.</Muted>;

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>When</TableHead>
          <TableHead>Admin</TableHead>
          <TableHead>What</TableHead>
          <TableHead>Founder</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {data.map((item) => (
          <TableRow key={item.activity_id}>
            <TableCell>{showDateTime(item.created_at)}</TableCell>
            <TableCell><code className="text-xs">{item.admin_user_id}</code></TableCell>
            <TableCell>{ACTION_TEXT[item.action]}</TableCell>
            <TableCell>
              {item.subject_user_id === null ? (
                item.action === "listed_founders" || item.action === "searched_founders"
                  ? "-"
                  : "(account deleted)"
              ) : (
                <Link href={`/founders/${item.subject_user_id}`} className="hover:underline">
                  <code className="text-xs">{item.subject_user_id}</code>
                </Link>
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
