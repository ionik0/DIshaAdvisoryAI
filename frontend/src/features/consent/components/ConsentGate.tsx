"use client";

// Shows the consent screen until the founder accepts the current text, then shows the page.
// The backend checks consent again on every request; this only saves a refused call.

import { type FormEvent, type ReactNode, useState } from "react";

import { errorText } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { Button } from "@/shared/ui/button";
import { Checkbox } from "@/shared/ui/checkbox";
import { ChoiceRow } from "@/shared/ui/Field";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { getConsent, giveConsent } from "../api";

export function ConsentGate({ children }: { children: ReactNode }) {
  const { data, error, loading, reload } = useLoad("consent", getConsent);
  const [storage, setStorage] = useState(false);
  const [disclaimer, setDisclaimer] = useState(false);
  const [anonymised, setAnonymised] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;
  if (data.accepted) return <>{children}</>;

  async function accept(event: FormEvent) {
    event.preventDefault();
    if (!data) return;
    setSending(true);
    setSendError(null);
    try {
      await giveConsent({
        version: data.notice.version,
        accept_storage: storage,
        accept_disclaimer: disclaimer,
        anonymised_use: anonymised,
      });
      reload();
    } catch (err) {
      setSendError(errorText(err));
    } finally {
      setSending(false);
    }
  }

  const notice = data.notice;
  return (
    <form onSubmit={accept} className="panel max-w-3xl">
      <p className="eyebrow">Consent</p>
      <h2>Before you start</h2>
      {notice.draft && (
        <p className="text-sm text-muted-foreground">Draft wording, version {notice.version}.</p>
      )}
      <ChoiceRow>
        <Checkbox className="mt-1" checked={storage}
          onCheckedChange={(value) => setStorage(value === true)} />
        <span>{notice.storage}</span>
      </ChoiceRow>
      <ChoiceRow>
        <Checkbox className="mt-1" checked={disclaimer}
          onCheckedChange={(value) => setDisclaimer(value === true)} />
        <span>{notice.disclaimer}</span>
      </ChoiceRow>
      <ChoiceRow>
        <Checkbox className="mt-1" checked={anonymised}
          onCheckedChange={(value) => setAnonymised(value === true)} />
        <span>{notice.anonymised_use} (optional)</span>
      </ChoiceRow>
      <div>
        <Button type="submit" disabled={!storage || !disclaimer || sending}>
          Accept and continue
        </Button>
      </div>
      {sendError && <ErrorLine text={sendError} />}
    </form>
  );
}
