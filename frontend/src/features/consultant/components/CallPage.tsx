"use client";

// The Personalised Call page: talk to a human Disha consultant.
// - Contact: Disha's phone and email (empty until Disha gives them; the Call button waits).
// - Included calls: the founder's plan includes some (Starter 1, Growth 1, Pro 2 a month). A
//   request takes one; Disha gets in touch through the founder's sign-in email. Cancelling an
//   open request gives the call back.
// - Extra calls: booked and paid on Topmate, outside this app.

import Link from "next/link";
import { useEffect, useState } from "react";

import { listBusinesses } from "@/features/businesses";
import { errorText } from "@/shared/lib/api";
import { dateTime, rupees } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Field } from "@/shared/ui/Field";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import { Textarea } from "@/shared/ui/textarea";

import { cancelCallRequest, getCallRequests, getConsultantPage, requestCall } from "../api";
import type { CallRequest, CallStatus, ConsultantPage } from "../types";

const MAX_NOTE_CHARS = 500; // the backend refuses longer notes

const STATUS_TEXT: Record<CallStatus, string> = {
  requested: "Waiting for Disha",
  done: "Done",
  cancelled: "Cancelled",
};

export function CallPage() {
  const page = useLoad("consultant", getConsultantPage);
  const businesses = useLoad("businesses", listBusinesses);
  const [businessId, setBusinessId] = useState("");

  // Pick the first business once the list arrives.
  useEffect(() => {
    if (businessId === "" && businesses.data && businesses.data.length > 0) {
      setBusinessId(businesses.data[0].business_id);
    }
  }, [businessId, businesses.data]);

  if (page.loading && !page.data) return <Loading />;
  if (page.error) return <ErrorLine text={page.error} />;
  if (!page.data) return null;

  return (
    <div className="grid gap-10">
      <ContactCard page={page.data} />
      <section>
        <h2>Calls in your plan</h2>
        <IncludedCalls page={page.data} />
        {page.data.calls_in_plan > 0 && businesses.data && businesses.data.length === 0 && (
          <p className="mt-3 text-sm">
            Add a business first, so Disha knows what the call is about.{" "}
            <Link href="/businesses" className="underline">Businesses</Link>
          </p>
        )}
        {businesses.error && <ErrorLine text={businesses.error} />}
        {businesses.data && businesses.data.length > 0 && (
          <>
            <Field label="Business" className="mt-4 w-full sm:w-80">
              <NativeSelect value={businessId} onChange={(e) => setBusinessId(e.target.value)}>
                {businesses.data.map((business) => (
                  <NativeSelectOption key={business.business_id} value={business.business_id}>
                    {business.name}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </Field>
            {businessId !== "" && (
              <Requests key={businessId} businessId={businessId}
                canRequest={page.data.calls_left > 0} onChange={page.reload} />
            )}
          </>
        )}
      </section>
      <ExtraCall page={page.data} />
    </div>
  );
}

function ContactCard({ page }: { page: ConsultantPage }) {
  const { phone, email } = page.contact;
  return (
    <section>
      <h2>Contact</h2>
      <div className="mt-3 flex flex-wrap items-center gap-4">
        {phone ? (
          <Button asChild>
            <a href={`tel:${phone}`}>Call {phone}</a>
          </Button>
        ) : (
          <>
            <Button type="button" disabled>Call</Button>
            <Muted>Calling turns on once the real number is added.</Muted>
          </>
        )}
      </div>
      {email && (
        <p className="mt-3 text-sm">
          Email: <a href={`mailto:${email}`} className="underline">{email}</a>
        </p>
      )}
      <p className="mt-3 text-sm text-muted-foreground">
        Share your business name and plan when you get in touch.
      </p>
    </section>
  );
}

function IncludedCalls({ page }: { page: ConsultantPage }) {
  if (page.calls_in_plan === 0) {
    return (
      <p className="mt-3 text-sm">
        Your plan has no included calls. Paid plans include them.{" "}
        <Link href="/plans" className="underline">See plans</Link>
      </p>
    );
  }
  return (
    <>
      <p className="mt-3 text-sm">
        {page.calls_left} of {page.calls_in_plan} left
        {page.refills_at ? `, more from ${dateTime(page.refills_at)}` : ""}.
      </p>
      <Muted>
        Request a call and a Disha consultant gets in touch through the email you signed in
        with.
      </Muted>
    </>
  );
}

function Requests({ businessId, canRequest, onChange }: {
  businessId: string;
  canRequest: boolean;
  onChange: () => void;
}) {
  const list = useLoad(`call-requests:${businessId}`, () => getCallRequests(businessId));
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  async function send(event: React.FormEvent) {
    event.preventDefault();
    setActionError(null);
    setBusy(true);
    try {
      await requestCall(businessId, note);
      setNote("");
      list.reload();
      onChange(); // the number of calls left changed
    } catch (err) {
      setActionError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function cancel(request: CallRequest) {
    if (!window.confirm("Cancel this call request? The call goes back to your plan.")) return;
    setActionError(null);
    setBusy(true);
    try {
      await cancelCallRequest(businessId, request.request_id);
      list.reload();
      onChange();
    } catch (err) {
      setActionError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {canRequest && (
        <form onSubmit={send} className="mt-4 grid gap-4">
          <Field label={`What would you like to talk about? Optional (${note.length} of ${MAX_NOTE_CHARS})`}
            className="max-w-none">
            <Textarea value={note} onChange={(e) => setNote(e.target.value)}
              maxLength={MAX_NOTE_CHARS} rows={3} disabled={busy} className="bg-background" />
          </Field>
          <div>
            <Button type="submit" disabled={busy}>
              {busy ? "Sending..." : "Request my included call"}
            </Button>
          </div>
        </form>
      )}
      {actionError && <ErrorLine text={actionError} />}
      {list.loading && !list.data && <Loading />}
      {list.error && <ErrorLine text={list.error} />}
      {list.data && list.data.length > 0 && (
        <ul className="mt-6 grid gap-3">
          {list.data.map((request) => (
            <li key={request.request_id} className="border-t pt-3 text-sm">
              <div className="flex flex-wrap items-center gap-3">
                <Badge variant="outline">{STATUS_TEXT[request.status]}</Badge>
                <span className="text-muted-foreground">{dateTime(request.created_at)}</span>
                {request.status === "requested" && (
                  <Button type="button" size="xs" variant="outline" disabled={busy}
                    onClick={() => void cancel(request)}>
                    Cancel
                  </Button>
                )}
              </div>
              {request.note && <p className="mt-2 whitespace-pre-wrap">{request.note}</p>}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function ExtraCall({ page }: { page: ConsultantPage }) {
  return (
    <section>
      <h2>Extra call</h2>
      <p className="mt-3 text-sm">
        {rupees(page.extra_call_inr)} a call ({rupees(page.extra_call_promo_inr)} with a promo
        code), booked and paid on Topmate.
      </p>
      <div className="mt-3">
        {page.contact.topmate_url ? (
          <Button asChild variant="outline">
            <a href={page.contact.topmate_url} target="_blank" rel="noopener noreferrer">
              Book on Topmate
            </a>
          </Button>
        ) : (
          <Muted>Booking turns on once the Topmate link is added.</Muted>
        )}
      </div>
    </section>
  );
}
