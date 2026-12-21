"use client";

// What the founder has used and has left on their plan.

import { dateTime } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { getMyUsage } from "../api";
import type { Kind } from "../types";

const KIND_TEXT: Record<Kind, string> = {
  board_session: "Board sessions",
  deep_research: "Deep research",
  quick_task: "Quick tasks",
};

export function UsageView() {
  const { data, error, loading } = useLoad("usage", getMyUsage);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;

  return (
    <>
      <p>
        Your plan: <strong>{data.plan}</strong>
        {data.plan_ends_at && ` until ${dateTime(data.plan_ends_at)}`}
      </p>
      <table>
        <thead>
          <tr>
            <th />
            <th>Used</th>
            <th>Left</th>
            <th>Refills</th>
          </tr>
        </thead>
        <tbody>
          {data.allowances.map((a) => (
            <tr key={a.kind}>
              <th scope="row">{KIND_TEXT[a.kind]}</th>
              <td>{a.used}</td>
              <td>{a.limit === 0 ? "not in your plan" : (a.left ?? "unlimited (fair use)")}</td>
              <td>{a.refills_at ? dateTime(a.refills_at) : "-"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h2>Fair use today</h2>
      <ul>
        {data.fair_use.map((f) => (
          <li key={f.kind}>
            {KIND_TEXT[f.kind]}: {f.used_today} of {f.limit_per_day} a day
          </li>
        ))}
      </ul>
    </>
  );
}
