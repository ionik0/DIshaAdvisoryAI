"use client";

// All founders, newest first, 20 a page, with a search by name or email. Each row opens the
// founder's page.

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { showDateTime, showDay } from "@/shared/lib/api";
import { useLoad } from "@/shared/lib/useLoad";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

import { listFounders } from "../api";

const PAGE_SIZE = 20; // the backend's page size (app/features/admin/config.py)
const MAX_SEARCH = 100;

export function FoundersList() {
  const [typed, setTyped] = useState("");
  const [search, setSearch] = useState(""); // what was last searched for
  const [offset, setOffset] = useState(0);
  const { data, error, loading } = useLoad(`${search}|${offset}`, () => listFounders(search, offset));

  function onSearch(event: FormEvent) {
    event.preventDefault();
    setSearch(typed.trim());
    setOffset(0);
  }

  return (
    <div className="space-y-6">
      <form onSubmit={onSearch} className="flex max-w-xl gap-2">
        <Input
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          maxLength={MAX_SEARCH}
          placeholder="Name or email"
          aria-label="Search founders by name or email"
        />
        <Button type="submit">Search</Button>
        {search !== "" && (
          <Button type="button" variant="outline" onClick={() => { setTyped(""); setSearch(""); setOffset(0); }}>
            Clear
          </Button>
        )}
      </form>

      {error !== null && <ErrorLine text={error} />}
      {loading && data === null && <Loading />}
      {data !== null && data.founders.length === 0 && (
        <Muted>{search === "" ? "No founders yet." : "No founder matches that search."}</Muted>
      )}
      {data !== null && data.founders.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Founder</TableHead>
              <TableHead>Plan</TableHead>
              <TableHead>Due date</TableHead>
              <TableHead>Last seen</TableHead>
              <TableHead>Signed up</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.founders.map((founder) => (
              <TableRow key={founder.user_id}>
                <TableCell>
                  <Link href={`/founders/${founder.user_id}`} className="font-medium hover:underline">
                    {founder.name ?? founder.email ?? founder.user_id}
                  </Link>
                  <div className="text-xs text-muted-foreground">{founder.email ?? "-"}</div>
                  {founder.deleting && <Badge variant="destructive">Account being deleted</Badge>}
                  {founder.joined_at === null && <Badge variant="outline">Never accepted the terms</Badge>}
                </TableCell>
                <TableCell>{founder.plan_name}</TableCell>
                <TableCell>{showDateTime(founder.plan_ends_at)}</TableCell>
                <TableCell>{showDay(founder.last_seen_on)}</TableCell>
                <TableCell>{showDateTime(founder.signed_up_at ?? founder.joined_at)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}

      {data !== null && (offset > 0 || data.has_more) && (
        <div className="flex items-center gap-3">
          <Button variant="outline" disabled={offset === 0 || loading}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
            Previous
          </Button>
          <span className="text-sm text-muted-foreground">
            {offset + 1} to {offset + data.founders.length}
          </span>
          <Button variant="outline" disabled={!data.has_more || loading}
            onClick={() => setOffset(offset + PAGE_SIZE)}>
            Next
          </Button>
        </div>
      )}
    </div>
  );
}
