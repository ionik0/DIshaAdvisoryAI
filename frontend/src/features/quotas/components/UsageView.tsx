"use client";

// What the founder has used and has left on their plan.

import { getCatalogue } from "@/features/plans";
import { dateTime } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading } from "@/shared/ui/Status";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/shared/ui/table";

import { getMyUsage } from "../api";
import type { Allowance, Kind } from "../types";

const KIND_TEXT: Record<Kind, string> = {
  board_session: "Board sessions",
  deep_research: "Deep research",
  call: "Consultant calls",
};

// What the "Left" cell says. On Pro, used-up sessions go on with standard models.
function leftText(a: Allowance): string {
  if (a.limit === 0) return "not in your plan";
  if (a.left === null) return "unlimited (fair use)";
  if (a.left === 0 && a.standard_after) return "0, now on standard models";
  return String(a.left);
}

export function UsageView() {
  const { data, error, loading } = useLoad("usage", getMyUsage);
  const catalogue = useLoad("plans", getCatalogue); // for the plan's name; its ID shows until then
  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;

  return (
    <>
      <div className="mb-10">
        <p className="eyebrow">Your plan</p>
        <p className="mt-2 text-3xl font-light tracking-[-0.01em]">
          {catalogue.data?.plans.find((plan) => plan.id === data.plan)?.name ?? data.plan}
        </p>
        {data.plan_ends_at && (
          <p className="mt-1 text-sm text-muted-foreground">Until {dateTime(data.plan_ends_at)}</p>
        )}
      </div>
      <div className="grid gap-8 sm:grid-cols-3">
        {data.allowances.map((a) => (
          <div key={a.kind} className="swiss-card">
            <p className="eyebrow">{KIND_TEXT[a.kind]}</p>
            <p className="mt-3 text-4xl font-light tabular-nums tracking-[-0.01em]">{a.used}</p>
            <p className="text-sm text-muted-foreground">used</p>
          </div>
        ))}
      </div>
      <Table className="mt-10">
        <TableHeader>
          <TableRow>
            <TableHead />
            <TableHead>Used</TableHead>
            <TableHead>Left</TableHead>
            <TableHead>Refills</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.allowances.map((a) => (
            <TableRow key={a.kind}>
              <TableHead scope="row" className="h-auto py-3 normal-case tracking-normal text-sm text-foreground">
                {KIND_TEXT[a.kind]}
              </TableHead>
              <TableCell className="tabular-nums">{a.used}</TableCell>
              <TableCell>
                {leftText(a)}
                {a.carried_over > 0 && (
                  <span className="block text-xs text-muted-foreground">
                    includes {a.carried_over} carried over from last month
                  </span>
                )}
              </TableCell>
              <TableCell className="text-muted-foreground">
                {a.refills_at ? dateTime(a.refills_at) : "-"}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <h2>Fair use today</h2>
      <ul className="grid list-none gap-0 border-t-2 border-rule pl-0!">
        {data.fair_use.map((f) => (
          <li key={f.kind} className="mt-0! flex justify-between border-b py-3 text-sm">
            <span>{KIND_TEXT[f.kind]}</span>
            <span className="tabular-nums text-muted-foreground">
              {f.used_today} of {f.limit_per_day} a day
            </span>
          </li>
        ))}
      </ul>
    </>
  );
}
