"use client";

import { type FormEvent, useState } from "react";

import type { Token } from "@/features/plans";
import { errorText } from "@/shared/lib/api";
import { rupees, rupeesExact } from "@/shared/lib/format";
import { Button } from "@/shared/ui/button";
import { Field } from "@/shared/ui/Field";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { ErrorLine, Muted } from "@/shared/ui/Status";

import { buyTokens, openPayment } from "../api";

export function TokenForm({ tokens, bundleSize }: { tokens: Token[]; bundleSize: number }) {
  const [chosen, setChosen] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function buy(event: FormEvent) {
    event.preventDefault();
    const [token, quantity] = chosen.split(":"); // for example "pro_board:5"
    setSending(true);
    setError(null);
    try {
      openPayment(await buyTokens(token, Number(quantity)));
    } catch (err) {
      setError(errorText(err));
      setSending(false);
    }
  }

  return (
    <form onSubmit={buy} className="panel">
      <h2>Buy session tokens</h2>
      <Muted>One token is one extra board session. Paid once, no autopay.</Muted>
      <Field label="Token">
        <NativeSelect value={chosen} onChange={(e) => setChosen(e.target.value)} required>
          <NativeSelectOption value="">Choose</NativeSelectOption>
          {tokens.flatMap((token) => [
            <NativeSelectOption key={`${token.id}:1`} value={`${token.id}:1`}>
              1 {token.name} token, {rupees(token.price_inr)}
            </NativeSelectOption>,
            <NativeSelectOption key={`${token.id}:${bundleSize}`} value={`${token.id}:${bundleSize}`}>
              {bundleSize} {token.name} tokens, {rupeesExact(token.bundle_price_inr)}
            </NativeSelectOption>,
          ])}
        </NativeSelect>
      </Field>
      <div>
        <Button type="submit" disabled={sending || chosen === ""}>
          {sending ? "Opening the payment page..." : "Pay with Razorpay"}
        </Button>
      </div>
      {error && <ErrorLine text={error} />}
    </form>
  );
}
