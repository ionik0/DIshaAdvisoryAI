"use client";

// The founder's businesses, and the New Business form.

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { errorText } from "@/shared/lib/api";
import { dateTime } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { createBusiness, getFormOptions, listBusinesses } from "../api";
import type { BusinessInput, FormOptions } from "../types";

export function BusinessesPanel() {
  const list = useLoad("businesses", listBusinesses);
  const options = useLoad("business-form-options", getFormOptions);

  return (
    <>
      <h2>Your businesses</h2>
      {list.loading && !list.data && <Loading />}
      {list.error && <ErrorLine text={list.error} />}
      {list.data && list.data.length === 0 && <p className="muted">No businesses yet.</p>}
      {list.data && list.data.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Industry</th>
              <th>Team</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((business) => (
              <tr key={business.business_id}>
                <td>
                  <Link href={`/businesses/${business.business_id}`}>{business.name}</Link>
                </td>
                <td>{business.industry}</td>
                <td>{business.team_size}</td>
                <td>{dateTime(business.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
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
    <form onSubmit={submit} className="box">
      <label>
        Name
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required />
      </label>
      <label>
        Industry
        <select value={industry} onChange={(e) => setIndustry(e.target.value)}>
          {options.industries.map((o) => (
            <option key={o.value} value={o.value}>{o.label}</option>
          ))}
        </select>
      </label>
      <label>
        Size
        <select value={size} onChange={(e) => setSize(e.target.value)}>
          {options.sizes.map((o) => (
            <option key={o.value} value={o.value}>{o.label}</option>
          ))}
        </select>
      </label>
      <label>
        Team size (including founders)
        <input type="number" min={1} value={teamSize}
          onChange={(e) => setTeamSize(e.target.value)} required />
      </label>
      <label>
        Capital in rupees (optional)
        <input type="number" min={0} value={capital} onChange={(e) => setCapital(e.target.value)} />
      </label>
      <label>
        Users (optional)
        <input type="number" min={0} value={users} onChange={(e) => setUsers(e.target.value)} />
      </label>
      <label>
        Paying users (optional)
        <input type="number" min={0} value={payingUsers}
          onChange={(e) => setPayingUsers(e.target.value)} />
      </label>
      <button type="submit" disabled={sending}>Create business</button>
      {error && <ErrorLine text={error} />}
    </form>
  );
}
