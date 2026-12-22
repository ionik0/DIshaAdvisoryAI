"use client";

// The founder's businesses, and the New Business form.

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { errorText } from "@/shared/lib/api";
import { dateTime } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { Button } from "@/shared/ui/button";
import { Field } from "@/shared/ui/Field";
import { Input } from "@/shared/ui/input";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/shared/ui/table";

import { createBusiness, getFormOptions, listBusinesses } from "../api";
import type { BusinessInput, FormOptions } from "../types";

export function BusinessesPanel() {
  const list = useLoad("businesses", listBusinesses);
  const options = useLoad("business-form-options", getFormOptions);

  return (
    <>
      <h2 className="mt-0">Your businesses</h2>
      {list.loading && !list.data && <Loading />}
      {list.error && <ErrorLine text={list.error} />}
      {list.data && list.data.length === 0 && <Muted>No businesses yet.</Muted>}
      {list.data && list.data.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Industry</TableHead>
              <TableHead>Team</TableHead>
              <TableHead>Created</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {list.data.map((business) => (
              <TableRow key={business.business_id}>
                <TableCell className="font-medium">
                  <Link href={`/businesses/${business.business_id}`}>{business.name}</Link>
                </TableCell>
                <TableCell>{business.industry}</TableCell>
                <TableCell>{business.team_size}</TableCell>
                <TableCell className="text-muted-foreground">
                  {dateTime(business.created_at)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}

      <h2>New business</h2>
      {options.error && <ErrorLine text={options.error} />}
      {options.data && <NewBusinessForm options={options.data} onCreated={list.reload} />}
    </>
  );
}

function optionalNumber(text: string): number | undefined {
  return text.trim() === "" ? undefined : Number(text);
}

function NewBusinessForm({ options, onCreated }: {
  options: FormOptions;
  onCreated: () => void;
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
        <Field label="Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required />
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
      <div>
        <Button type="submit" disabled={sending}>Create business</Button>
      </div>
      {error && <ErrorLine text={error} />}
    </form>
  );
}
