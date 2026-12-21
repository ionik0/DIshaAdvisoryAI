"use client";

// Where Razorpay sends the founder back, and where an autopay payment starts (Razorpay's autopay
// page opens in a new tab and doesn't send them back). It never trusts the address it was opened with: it asks
// the backend, which hears from Razorpay itself.

import Link from "next/link";
import { useEffect, useState } from "react";

import { errorText } from "@/shared/lib/api";
import { dateTime } from "@/shared/lib/format";
import { ErrorLine } from "@/shared/ui/Status";

import { checkOrder } from "../api";
import type { Order } from "../types";

const WAIT_MS = 3000;
const MAX_CHECKS = 10; // about half a minute, then the founder can ask again

export function PaymentResult({ orderId }: { orderId: string }) {
  const [order, setOrder] = useState<Order | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checks, setChecks] = useState(0);
  const paid = order?.status === "paid";
  const waiting = !paid && checks < MAX_CHECKS;

  useEffect(() => {
    if (!waiting) return;
    let current = true; // ignore an answer that arrives after the page closed
    const timer = setTimeout(
      () => {
        checkOrder(orderId)
          .then((result) => {
            if (!current) return;
            setOrder(result);
            setError(null);
          })
          .catch((err: unknown) => {
            if (current) setError(errorText(err));
          })
          .finally(() => {
            if (current) setChecks((n) => n + 1);
          });
      },
      checks === 0 ? 0 : WAIT_MS,
    );
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [orderId, checks, waiting]);

  // Coming back from the payment tab: ask again.
  useEffect(() => {
    const again = () => setChecks((n) => (n >= MAX_CHECKS ? 0 : n));
    window.addEventListener("focus", again);
    return () => window.removeEventListener("focus", again);
  }, []);

  if (order && paid) {
    return (
      <section role="status">
        <h2>Payment received</h2>
        <p>
          {order.tokens > 0
            ? `Your ${order.tokens} session token(s) are ready`
            : "Your plan has started"}
          {order.ends_at && ` and valid until ${dateTime(order.ends_at)}`}.
          {order.autopay && " The next month is charged by itself until you turn autopay off."}
        </p>
        <Link href="/businesses">Go to my businesses</Link>
      </section>
    );
  }

  return (
    <section>
      {order?.autopay && order.payment_url?.startsWith("https://") && (
        <p>
          <a href={order.payment_url} target="_blank" rel="noopener noreferrer">
            Open Razorpay to pay and allow autopay
          </a>{" "}
          (opens a new tab). Then come back to this page.
        </p>
      )}
      {waiting ? (
        <p role="status">Checking your payment...</p>
      ) : (
        <>
          <p role="status">
            We have not received this payment yet. If money left your account, wait a few minutes
            and check again. Do not pay twice.
          </p>
          <button type="button" onClick={() => setChecks(0)}>
            Check again
          </button>
        </>
      )}
      {error && <ErrorLine text={error} />}
    </section>
  );
}
