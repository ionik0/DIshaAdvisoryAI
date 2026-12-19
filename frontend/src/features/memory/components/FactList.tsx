"use client";

// What the board knows about a business. New facts are used only after the founder confirms them.

import { useState } from "react";

import { errorText } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { confirmFact, getFacts, rejectFact } from "../api";

export function FactList({ businessId }: { businessId: string }) {
  const { data, error, loading, reload } = useLoad(
    `facts:${businessId}`, () => getFacts(businessId),
  );
  const [actionError, setActionError] = useState<string | null>(null);

  async function act(action: typeof confirmFact, factId: string) {
    setActionError(null);
    try {
      await action(businessId, factId);
      reload();
    } catch (err) {
      setActionError(errorText(err));
    }
  }

  return (
    <>
      <h2>Business facts</h2>
      {loading && !data && <Loading />}
      {error && <ErrorLine text={error} />}
      {actionError && <ErrorLine text={actionError} />}
      {data && (
        <>
          {data.pending.length > 0 && (
            <>
              <p>The board spotted these in your questions. Confirm the ones that are right:</p>
              <ul>
                {data.pending.map((fact) => (
                  <li key={fact.fact_id}>
                    {fact.label}: <strong>{fact.value}</strong>{" "}
                    <button type="button" onClick={() => act(confirmFact, fact.fact_id)}>
                      Confirm
                    </button>{" "}
                    <button type="button" onClick={() => act(rejectFact, fact.fact_id)}>
                      Reject
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
          {data.confirmed.length === 0 && <p className="muted">No confirmed facts yet.</p>}
          <ul>
            {data.confirmed.map((fact) => (
              <li key={fact.fact_id}>
                {fact.label}: {fact.value}
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}
