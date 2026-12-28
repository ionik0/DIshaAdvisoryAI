"use client";

// What the board knows about a business. New facts are used only after the founder confirms them.

import { useAction } from "@/shared/lib/useAction";
import { useLoad } from "@/shared/lib/useLoad";
import { Button } from "@/shared/ui/button";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";

import { confirmFact, getFacts, rejectFact } from "../api";

export function FactList({ businessId }: { businessId: string }) {
  const { data, error, loading, reload } = useLoad(
    `facts:${businessId}`, () => getFacts(businessId),
  );
  const { busy, error: actionError, run } = useAction();

  function act(action: typeof confirmFact, factId: string) {
    void run(async () => {
      await action(businessId, factId);
      reload();
    });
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
              <div className="panel">
                <p>The board spotted these in your questions. Confirm the ones that are right:</p>
                <ul className="list-none border-t pl-0!">
                  {data.pending.map((fact) => (
                    <li key={fact.fact_id}
                      className="mt-0! flex flex-wrap items-center justify-between gap-3 border-b py-3">
                      <span className="text-sm">
                        <span className="text-muted-foreground">{fact.label}:</span>{" "}
                        <strong className="font-medium">{fact.value}</strong>
                      </span>
                      <span className="flex gap-2">
                        <Button type="button" size="sm" disabled={busy}
                          onClick={() => act(confirmFact, fact.fact_id)}>
                          Confirm
                        </Button>
                        <Button type="button" size="sm" variant="outline" disabled={busy}
                          onClick={() => act(rejectFact, fact.fact_id)}>
                          Reject
                        </Button>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            </>
          )}
          {data.confirmed.length === 0 && <Muted>No confirmed facts yet.</Muted>}
          {data.confirmed.length > 0 && (
            <dl className="grid border-t-2 border-rule sm:grid-cols-2">
              {data.confirmed.map((fact) => (
                <div key={fact.fact_id} className="border-b py-3 sm:odd:pr-6 sm:even:pl-6">
                  <dt className="eyebrow">{fact.label}</dt>
                  <dd className="mt-1">{fact.value}</dd>
                </div>
              ))}
            </dl>
          )}
        </>
      )}
    </>
  );
}
