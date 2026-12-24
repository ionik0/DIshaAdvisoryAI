"use client";

// "Check with Razorpay" for one order or autopay setup. The backend asks Razorpay and records the
// payment only if Razorpay confirms it and it matches the order (ANSWERS 124, 127). Nothing is
// ever started by hand from here.

import { useState } from "react";

import { errorText, showDateTime } from "@/shared/lib/api";
import { Button } from "@/shared/ui/button";

import { checkPayment } from "../api";
import type { PaymentCheck } from "../types";

/** The sentence to show for what Razorpay said. */
export function checkText(check: PaymentCheck): string {
  switch (check.outcome) {
    case "now_paid":
      return `Razorpay has this payment. It is now recorded and the plan or tokens are on, until ${showDateTime(check.plan_ends_at)}.`;
    case "already_paid":
      return "This payment was already recorded. Nothing changed.";
    case "not_paid":
      return "Razorpay has no payment for this yet. Nothing changed.";
    case "does_not_match":
      return "Razorpay shows a payment, but it does not match this order (amount, currency or payment page). Nothing changed. Look it up in the Razorpay dashboard.";
    case "ended":
      return "This autopay has ended. Nothing changed.";
  }
}

type Props = {
  userId: string;
  orderId: string;
  onDone: (message: string, paidNow: boolean) => void;
};

export function CheckButton({ userId, orderId, onDone }: Props) {
  const [checking, setChecking] = useState(false);

  async function onClick() {
    setChecking(true);
    try {
      const check = await checkPayment(userId, orderId);
      onDone(checkText(check), check.outcome === "now_paid");
    } catch (error: unknown) {
      onDone(errorText(error), false);
    } finally {
      setChecking(false);
    }
  }

  return (
    <Button type="button" size="sm" variant="outline" disabled={checking} onClick={onClick}>
      {checking ? "Checking..." : "Check with Razorpay"}
    </Button>
  );
}
