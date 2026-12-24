"use client";

// The first page: how many founders, how many opened the app today, and which plans sell most.

import Link from "next/link";

import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading, Muted } from "@/shared/ui/Status";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

import { getOverview } from "../api";

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="border-t-2 border-foreground pt-3">
      <div className="text-3xl font-bold tabular-nums">{value}</div>
      <div className="text-sm text-muted-foreground">{label}</div>
    </div>
  );
}

export function OverviewPanel() {
  const { data, error, loading } = useLoad("overview", getOverview);
  if (loading && data === null) return <Loading />;
  if (error !== null) return <ErrorLine text={error} />;
  if (data === null) return null;

  return (
    <div className="space-y-10">
      <div className="grid grid-cols-2 gap-6 md:grid-cols-6">
        <Stat label="Founders" value={data.founders.founders} />
        <Stat label="Active today (India time)" value={data.founders.active_today} />
        <Stat label="New this week" value={data.founders.new_this_week} />
        <Stat label="On the Free plan now" value={data.free_now} />
        <Stat label="Businesses" value={data.businesses} />
        <Link href="/calls" className="hover:underline">
          <Stat label="Call requests waiting" value={data.calls_waiting} />
        </Link>
      </div>

      <section className="space-y-3">
        <h2 className="text-lg font-bold">Most bought</h2>
        {data.plans.length === 0 ? (
          <Muted>Nothing bought yet.</Muted>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>What</TableHead>
                <TableHead className="text-right">Purchases</TableHead>
                <TableHead className="text-right">Founders who bought it</TableHead>
                <TableHead className="text-right">On it now</TableHead>
                <TableHead className="text-right">Tokens bought</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.plans.map((row) => (
                <TableRow key={`${row.kind}-${row.plan}`}>
                  <TableCell>
                    {row.kind === "plan" ? `${row.plan_name} plan` : `Tokens for the ${row.plan_name} board`}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{row.purchases}</TableCell>
                  <TableCell className="text-right tabular-nums">{row.founders}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {row.kind === "plan" ? row.on_it_now : "-"}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {row.kind === "tokens" ? row.tokens : "-"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </section>
    </div>
  );
}
