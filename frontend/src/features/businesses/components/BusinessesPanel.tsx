"use client";

// The founder's businesses, and the New business form (shown at once when there are none).

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { errorText } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { ArrowRightIcon, PlusIcon } from "lucide-react";
import { Button } from "@/shared/ui/button";
import { Field } from "@/shared/ui/Field";
import { Input } from "@/shared/ui/input";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";

import { createBusiness, getFormOptions, listBusinesses } from "../api";
import { labelsFrom } from "../labels";
import type { BusinessInput, FormOptions } from "../types";

export function BusinessesPanel() {
  const list = useLoad("businesses", listBusinesses);
  const options = useLoad("business-form-options", getFormOptions);
  const [adding, setAdding] = useState(false);
  const empty = list.data !== null && list.data.length === 0;
  const labels = labelsFrom(options.data);

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4 border-t-2 border-rule pt-6">
        <p className="text-sm text-muted-foreground">Each business keeps its own sessions.</p>
        {!adding && !empty && (
          <Button type="button" variant="outline" onClick={() => setAdding(true)}>
            <PlusIcon aria-hidden="true" />
            New business
          </Button>
        )}
      </div>
      {list.loading && !list.data && <Loading />}
      {list.error && <ErrorLine text={list.error} />}
      {list.data && list.data.length > 0 && (
        <ul className="mt-6 list-none border-t pl-0!">
          {list.data.map((business) => (
            <li key={business.business_id} className="mt-0! border-b">
              <Link href={`/businesses/${encodeURIComponent(business.business_id)}`}
                data-slot="business-link"
                className="group grid min-h-16 grid-cols-[minmax(0,1fr)_auto] items-center gap-4 py-4 transition-colors duration-200 hover:bg-muted/60 md:grid-cols-[minmax(0,4fr)_minmax(0,6fr)_auto]">
                <span className="truncate text-xl font-light tracking-[-0.01em]">{business.name}</span>
                <span className="hidden text-sm text-muted-foreground md:block">
                  {labels.industry(business.industry)}, {labels.size(business.size)}, team of {business.team_size}
                </span>
                <ArrowRightIcon className="size-4 text-muted-foreground transition-colors duration-200 group-hover:text-foreground"
                  aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      )}

      {(adding || empty) && (
        <>
          <h2>{empty ? "Tell the board about your business" : "New business"}</h2>
          {empty && <Muted>No businesses yet. Add your first one to start a session.</Muted>}
          {options.error && <ErrorLine text={options.error} />}
          {options.data && (
            <NewBusinessForm options={options.data}
              onCancel={empty ? undefined : () => setAdding(false)}
              onCreated={() => {
                setAdding(false);
                list.reload();
              }} />
          )}
        </>
      )}
    </>
  );
}

function optionalNumber(text: string): number | undefined {
  return text.trim() === "" ? undefined : Number(text);
}

function NewBusinessForm({ options, onCreated, onCancel }: {
  options: FormOptions;
  onCreated: () => void;
  onCancel?: () => void; // no Cancel for the first business
}) {
  const [name, setName] = useState("");
  const [industry, setIndustry] = useState(options.industries[0]?.value ?? "");
  const [size, setSize] = useState(options.sizes[0]?.value ?? "");
  const [teamSize, setTeamSize] = useState("1");
  const [capital, setCapital] = useState("");
  const [users, setUsers] = useState("");
  const [payingUsers, setPayingUsers] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const input: BusinessInput = {
      name,
      industry,
      size,
      team_size: Number(teamSize),
      capital_inr: optionalNumber(capital),
      users: optionalNumber(users),
      paying_users: optionalNumber(payingUsers),
    };
    setSending(true);
    setError(null);
    try {
      await createBusiness(input);
      setName("");
      onCreated();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSending(false);
    }
  }

  return (
    <form onSubmit={submit} className="panel">
      <div className="grid gap-6 md:grid-cols-2">
        <Field label="Business name">
          <Input placeholder="e.g. Kulhad Co." value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required />
        </Field>
        <Field label="Industry">
          <NativeSelect value={industry} onChange={(e) => setIndustry(e.target.value)}>
            {options.industries.map((o) => (
              <NativeSelectOption key={o.value} value={o.value}>{o.label}</NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
        <Field label="Size">
          <NativeSelect value={size} onChange={(e) => setSize(e.target.value)}>
            {options.sizes.map((o) => (
              <NativeSelectOption key={o.value} value={o.value}>{o.label}</NativeSelectOption>
            ))}
          </NativeSelect>
        </Field>
        <Field label="Team size (including founders)">
          <Input type="number" min={1} value={teamSize}
            onChange={(e) => setTeamSize(e.target.value)} required />
        </Field>
        <Field label="Capital in rupees (optional)">
          <Input type="number" min={0} value={capital} onChange={(e) => setCapital(e.target.value)} />
        </Field>
        <Field label="Users (optional)">
          <Input type="number" min={0} value={users} onChange={(e) => setUsers(e.target.value)} />
        </Field>
        <Field label="Paying users (optional)">
          <Input type="number" min={0} value={payingUsers}
            onChange={(e) => setPayingUsers(e.target.value)} />
        </Field>
      </div>
      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={sending}>
          {sending ? "Creating..." : "Create business"}
        </Button>
        {onCancel && (
          <Button type="button" variant="ghost" onClick={onCancel} disabled={sending}>Cancel</Button>
        )}
      </div>
      {error && <ErrorLine text={error} />}
    </form>
  );
}
