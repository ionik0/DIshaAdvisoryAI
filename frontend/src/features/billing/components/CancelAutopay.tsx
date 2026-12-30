"use client";

import { useState } from "react";

import { useAction } from "@/shared/lib/useAction";
import { Button } from "@/shared/ui/button";
import { ErrorLine } from "@/shared/ui/Status";

import { cancelAutopay } from "../api";

export function CancelAutopay({ onDone }: { onDone: () => void }) {
  const [asking, setAsking] = useState(false);
  const { busy: sending, error, run } = useAction();

  function cancel() {
    void run(async () => {
      await cancelAutopay();
      onDone();
    }, { keepBusy: true });
  }

  if (!asking) {
    return (
      <div className="mt-6">
        <Button type="button" variant="outline" onClick={() => setAsking(true)}>
          Turn off autopay
        </Button>
      </div>
    );
  }
  return (
    <div className="panel">
      <p>You will not be charged again. Your plan runs until the month you paid for ends.</p>
      <div className="flex flex-wrap gap-3">
        <Button type="button" variant="destructive" onClick={cancel} disabled={sending}>
          {sending ? "Turning off..." : "Yes, turn off autopay"}
        </Button>
        <Button type="button" variant="outline" onClick={() => setAsking(false)} disabled={sending}>
          Keep it on
        </Button>
      </div>
      {error && <ErrorLine text={error} />}
    </div>
  );
}
