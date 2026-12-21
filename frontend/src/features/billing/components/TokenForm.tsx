"use client";

import { type FormEvent, useState } from "react";

import type { Token } from "@/features/plans";
import { errorText } from "@/shared/lib/api";
import { rupees, rupeesExact } from "@/shared/lib/format";
import { ErrorLine } from "@/shared/ui/Status";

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
    <form onSubmit={buy} className="box">
      <h2>Buy session tokens</h2>
      <p className="muted">One token is one extra board session. Paid once, no autopay.</p>
      <label>
        Token
        <select value={chosen} onChange={(e) => setChosen(e.target.value)} required>
          <option value="">Choose</option>
          {tokens.flatMap((token) => [
            <option key={`${token.id}:1`} value={`${token.id}:1`}>
              1 {token.name} token, {rupees(token.price_inr)}
            </option>,
            <option key={`${token.id}:${bundleSize}`} value={`${token.id}:${bundleSize}`}>
              {bundleSize} {token.name} tokens, {rupeesExact(token.bundle_price_inr)}
            </option>,
          ])}
        </select>
      </label>
      <button type="submit" disabled={sending || chosen === ""}>
        {sending ? "Opening the payment page..." : "Pay with Razorpay"}
      </button>
      {error && <ErrorLine text={error} />}
    </form>
  );
}
