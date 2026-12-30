"use client";

import { type FormEvent, useState } from "react";

import type { Token } from "@/features/plans";
import { rupees, rupeesExact } from "@/shared/lib/format";
import { useAction } from "@/shared/lib/useAction";
import { Button } from "@/shared/ui/button";
import { Field } from "@/shared/ui/Field";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { ErrorLine, Muted } from "@/shared/ui/Status";

import { buyTokens, openPayment } from "../api";

export function TokenForm({ tokens, bundleSize }: { tokens: Token[]; bundleSize: number }) {
  const [chosen, setChosen] = useState("");
  const { busy: sending, error, run } = useAction();

  function buy(event: FormEvent) {
    event.preventDefault();
    const [token, quantity] = chosen.split(":"); // for example "pro_board:5"
    void run(async () => {
      openPayment(await buyTokens(token, Number(quantity)));
    }, { keepBusy: true }); // the button stays off while the payment page opens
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
