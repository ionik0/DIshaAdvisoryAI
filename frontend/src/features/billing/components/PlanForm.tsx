"use client";

import { type FormEvent, useState } from "react";

import type { Plan } from "@/features/plans";
import { errorText } from "@/shared/lib/api";
import { rupees } from "@/shared/lib/format";
import { ErrorLine } from "@/shared/ui/Status";

import { buyPlan, openPayment } from "../api";
import type { MyPlan } from "../types";

function priceText(plan: Plan): string {
  if (plan.billing === "monthly_autopay") return `${rupees(plan.price_inr)} a month, autopay`;
  return `${rupees(plan.price_inr)} once, for ${plan.expires_after_months} months`;
}

export function PlanForm({ plans, current }: { plans: Plan[]; current: MyPlan }) {
  const [chosen, setChosen] = useState("");
  const [college, setCollege] = useState("");
  const [replace, setReplace] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const hasPaidPlan = current.ends_at !== null;
  const autopay = plans.find((plan) => plan.id === chosen)?.billing === "monthly_autopay";

  async function buy(event: FormEvent) {
    event.preventDefault();
    setSending(true);
    setError(null);
    try {
      openPayment(await buyPlan(chosen, college.trim().toUpperCase(), replace));
      // The button stays off while the page changes.
    } catch (err) {
      setError(errorText(err));
      setSending(false);
    }
  }

  return (
    <form onSubmit={buy} className="box">
      <h2>Buy a plan</h2>
      {plans.map((plan) => (
        <label key={plan.id}>
          <input
            type="radio"
            name="plan"
            value={plan.id}
            checked={chosen === plan.id}
            onChange={() => setChosen(plan.id)}
          />{" "}
          {plan.name}: {priceText(plan)}, {plan.board_sessions} board sessions
          {plan.refill === "monthly" && " a month"}
        </label>
      ))}
      <label>
        College code (optional)
        <input
          value={college}
          onChange={(e) => setCollege(e.target.value)}
          maxLength={20}
          pattern="[A-Za-z0-9\-]{2,20}"
          title="2 to 20 letters, numbers or hyphens"
        />
      </label>
      {hasPaidPlan && (
        <label>
          <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />{" "}
          Replace my {current.plan_name} plan now. What is left on it is lost.
        </label>
      )}
      {autopay && (
        <p>
          You pay the first month now and allow Razorpay to charge the same amount every month. You
          can turn autopay off here at any time.
        </p>
      )}
      <button type="submit" disabled={sending || chosen === "" || (hasPaidPlan && !replace)}>
        {sending ? "Opening the payment page..." : "Pay with Razorpay"}
      </button>
      <p className="muted">
        You pay on Razorpay&apos;s page. We never see your UPI PIN or card.
      </p>
      {error && <ErrorLine text={error} />}
    </form>
  );
}
