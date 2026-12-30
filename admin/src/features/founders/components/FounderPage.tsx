"use client";

// One founder: who they are, their plan and due date, tokens left, their last 20 payments with
// whether each was received, and their Pro monthly autopay setups. A payment that shows "Not paid
// yet" although the founder says they paid is fixed with "Check with Razorpay": the backend asks
// Razorpay and records only a payment Razorpay confirms. Nothing else on this page changes data.

import Link from "next/link";
import { useState } from "react";

import { showDateTime, showDay } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { Badge } from "@/shared/ui/badge";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

import { getFounder } from "../api";
import type { AutopaySetup, Payment } from "../types";
import { CheckButton } from "./CheckButton";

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

const SETUP_STATUS: Record<AutopaySetup["status"], string> = {
  created: "No month received yet",
  active: "On",
  ended: "Ended",
};

export function FounderPage({ userId }: { userId: string }) {
  const { data, error, loading, reload } = useLoad(userId, () => getFounder(userId));
  const [notice, setNotice] = useState<string | null>(null); // what the last check found

  function onChecked(message: string, paidNow: boolean) {
    setNotice(message);
    if (paidNow) reload(); // show the new plan, due date and payment status
  }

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

      {notice !== null && (
        <p role="status" className="border-l-2 border-foreground pl-3 text-sm">{notice}</p>
      )}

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
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="outline">Not paid yet</Badge>
                        <CheckButton userId={data.user_id} orderId={payment.order_id} onDone={onChecked} />
                      </div>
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

      <section className="space-y-3">
        <h2 className="text-lg font-bold">Autopay setups (Pro monthly)</h2>
        <Muted>
          Each paid month is in the payments above. A first month Razorpay took but we missed shows
          here as &quot;No month received yet&quot;.
        </Muted>
        {billing.autopay_setups.length === 0 ? (
          <Muted>No autopay setups.</Muted>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Started</TableHead>
                <TableHead>Plan</TableHead>
                <TableHead className="text-right">Each month</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Setup</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {billing.autopay_setups.map((setup) => (
                <TableRow key={setup.subscription_id}>
                  <TableCell>{showDateTime(setup.created_at)}</TableCell>
                  <TableCell>{setup.plan}</TableCell>
                  <TableCell className="text-right tabular-nums">Rs {setup.amount_inr}</TableCell>
                  <TableCell>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={setup.status === "active" ? "default" : "outline"}>
                        {SETUP_STATUS[setup.status]}
                      </Badge>
                      {setup.status !== "ended" && (
                        <CheckButton userId={data.user_id} orderId={setup.subscription_id} onDone={onChecked} />
                      )}
                    </div>
                  </TableCell>
                  <TableCell><code className="text-xs">{setup.subscription_id}</code></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </section>
    </div>
  );
}
