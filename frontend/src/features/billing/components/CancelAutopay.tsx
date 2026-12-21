"use client";

import { useState } from "react";

import { errorText } from "@/shared/lib/api";
import { ErrorLine } from "@/shared/ui/Status";

import { cancelAutopay } from "../api";

export function CancelAutopay({ onDone }: { onDone: () => void }) {
  const [asking, setAsking] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function cancel() {
    setSending(true);
    setError(null);
    try {
      await cancelAutopay();
      onDone();
    } catch (err) {
      setError(errorText(err));
      setSending(false);
    }
  }

  if (!asking) {
    return (
      <button type="button" onClick={() => setAsking(true)}>
        Turn off autopay
      </button>
    );
  }
  return (
    <div className="box">
      <p>You will not be charged again. Your plan runs until the month you paid for ends.</p>
      <button type="button" onClick={cancel} disabled={sending}>
        {sending ? "Turning off..." : "Yes, turn off autopay"}
      </button>{" "}
      <button type="button" onClick={() => setAsking(false)} disabled={sending}>
        Keep it on
      </button>
      {error && <ErrorLine text={error} />}
    </div>
  );
}
