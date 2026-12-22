"use client";

import { type FormEvent, useState } from "react";

import type { Plan } from "@/features/plans";
import { errorText } from "@/shared/lib/api";
import { rupees } from "@/shared/lib/format";
import { Button } from "@/shared/ui/button";
import { Checkbox } from "@/shared/ui/checkbox";
import { ChoiceRow, Field } from "@/shared/ui/Field";
import { Input } from "@/shared/ui/input";
import { RadioGroup, RadioGroupItem } from "@/shared/ui/radio-group";
import { ErrorLine, Muted } from "@/shared/ui/Status";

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
    <form onSubmit={buy} className="panel">
      <h2>Buy a plan</h2>
      <RadioGroup name="plan" value={chosen} onValueChange={setChosen}
        className="grid gap-0 border-t" aria-label="Plan">
        {plans.map((plan) => (
          <label key={plan.id}
            className="flex cursor-pointer items-center gap-4 border-b py-4 transition-colors duration-200 hover:bg-background/60 has-[[data-state=checked]]:bg-background">
            <RadioGroupItem value={plan.id} className="ml-3" />
            <span className="grid gap-0.5 text-sm">
              <span className="font-medium">{plan.name}</span>
              <span className="text-muted-foreground">
                {priceText(plan)}, {plan.board_sessions} board sessions
                {plan.refill === "monthly" && " a month"}
              </span>
            </span>
          </label>
        ))}
      </RadioGroup>
      <Field label="College code (optional)">
        <Input
          value={college}
          onChange={(e) => setCollege(e.target.value)}
          maxLength={20}
          pattern="[A-Za-z0-9\-]{2,20}"
          title="2 to 20 letters, numbers or hyphens"
        />
      </Field>
      {hasPaidPlan && (
        <ChoiceRow>
          <Checkbox className="mt-1" checked={replace}
            onCheckedChange={(value) => setReplace(value === true)} />
          <span>Replace my {current.plan_name} plan now. What is left on it is lost.</span>
        </ChoiceRow>
      )}
      {autopay && (
        <p>
          You pay the first month now and allow Razorpay to charge the same amount every month. You
          can turn autopay off here at any time.
        </p>
      )}
      <div>
        <Button type="submit" disabled={sending || chosen === "" || (hasPaidPlan && !replace)}>
          {sending ? "Opening the payment page..." : "Pay with Razorpay"}
        </Button>
      </div>
      <Muted>You pay on Razorpay&apos;s page. We never see your UPI PIN or card.</Muted>
      {error && <ErrorLine text={error} />}
    </form>
  );
}
