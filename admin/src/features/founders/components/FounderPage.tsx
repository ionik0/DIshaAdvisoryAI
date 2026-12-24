"use client";

// One founder, read only: who they are, their plan and due date, tokens left, and their last 20
// payments with whether each was received. A payment that shows "Not paid yet" although the
// founder says they paid is what "Check with Razorpay" (the next admin step) will fix.

import Link from "next/link";

import { showDateTime, showDay } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { Badge } from "@/shared/ui/badge";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

import { getFounder } from "../api";
import type { Payment } from "../types";

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[12rem_1fr] gap-4 border-b py-2 text-sm">
      <dt className="text-muted-foreground">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function whatWasBought(payment: Payment): string {
  return payment.tokens > 0 ? `${payment.tokens} tokens (${payment.plan} board)` : payment.plan;
}

export function FounderPage({ userId }: { userId: string }) {
  const { data, error, loading } = useLoad(userId, () => getFounder(userId));
  if (loading && data === null) return <Loading />;
  if (error !== null) return <ErrorLine text={error} />;
  if (data === null) return null;
  const billing = data.billing;

  return (
    <div className="space-y-10">
      <div className="space-y-1">
        <Link href="/founders" className="text-sm hover:underline">Back to founders</Link>
        <h1 className="text-2xl font-bold">{data.name ?? data.email ?? data.user_id}</h1>
        {data.deleting && <Badge variant="destructive">Account being deleted (30 days)</Badge>}
      </div>

      <dl>
        <Row label="Email">{data.email ?? "-"}</Row>
        <Row label="Clerk user ID"><code>{data.user_id}</code></Row>
        <Row label="Signed up (Clerk)">{showDateTime(data.signed_up_at)}</Row>
        <Row label="Accepted the terms">{data.joined_at === null ? "Not yet" : showDateTime(data.joined_at)}</Row>
        <Row label="Last seen">{showDay(data.last_seen_on)}</Row>
        <Row label="Businesses">{data.businesses}</Row>
      </dl>

      <section className="space-y-3">
        <h2 className="text-lg font-bold">Plan</h2>
        <dl>
          <Row label="Plan now">{billing.plan_name}</Row>
          <Row label="Started">{showDateTime(billing.started_at)}</Row>
          <Row label="Due date (plan ends)">{showDateTime(billing.ends_at)}</Row>
          <Row label="Autopay">{billing.autopay ? "On" : "Off"}</Row>
          <Row label="Tokens left">
            {billing.tokens.length === 0
              ? "None"
              : billing.tokens.map((t) => `${t.left} ${t.name} (first expire ${showDateTime(t.first_ends_at)})`).join(", ")}
          </Row>
        </dl>
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-bold">Payments</h2>
        {billing.payments.length === 0 ? (
          <Muted>No payments yet.</Muted>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Started</TableHead>
                <TableHead>What</TableHead>
                <TableHead className="text-right">Amount</TableHead>
                <TableHead>Payment</TableHead>
                <TableHead>Plan ends</TableHead>
                <TableHead>Order</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {billing.payments.map((payment) => (
                <TableRow key={payment.order_id}>
                  <TableCell>{showDateTime(payment.created_at)}</TableCell>
                  <TableCell>
                    {whatWasBought(payment)}
                    {payment.autopay && <span className="text-muted-foreground"> (autopay)</span>}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">Rs {payment.amount_inr}</TableCell>
                  <TableCell>
                    {payment.status === "paid" ? (
                      <Badge>Received {showDateTime(payment.paid_at)}</Badge>
                    ) : (
                      <Badge variant="outline">Not paid yet</Badge>
                    )}
                  </TableCell>
                  <TableCell>{showDateTime(payment.plan_ends_at)}</TableCell>
                  <TableCell><code className="text-xs">{payment.order_id}</code></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </section>
    </div>
  );
}
