export const modes = {
  offline: "Check the software",
  saved: "Import saved answers",
  review: "Recheck flagged answers",
  all: "Check all AI answers",
} as const;
export const scores: Record<string, string> = {
  pass: "Passed", fail: "Failed", review: "Review", untested: "Untested",
};
export type Mode = keyof typeof modes;
export type Decision = "accepted" | "needs_fix";
export type Run = {
  id: string; mode: Mode; status: string; created: number; stop: number;
  total: number; complete: number;
  summary?: { message?: string; version?: string; checks?: { pass: number; fail: number; untested: number } };
};
export type Row = {
  case_id: string; status: string; decision?: Decision;
  question?: string; rubric?: string; case_signature?: string;
};
export type Flag = Pick<Row, "case_id" | "status" | "decision"> & { run: string };
export type History = { enabled: boolean; live: boolean; runs: Run[]; attention: Flag[] };

const rank: Record<string, number> = { fail: 0, review: 1, pass: 2 };

export function compareAnswers(current: Row[], baseline: Row[]) {
  const prior = new Map(baseline.map((row) => [row.case_id, row]));
  const changes: { caseId: string; before: string; after: string; improved: boolean }[] = [];
  let unchanged = 0;
  let excluded = 0;
  for (const row of current) {
    const old = prior.get(row.case_id);
    const sameScenario = old && (old.case_signature && row.case_signature
      ? old.case_signature === row.case_signature
      : !!old.question && old.question === row.question && old.rubric === row.rubric);
    if (!sameScenario || !old || rank[old.status] === undefined || rank[row.status] === undefined) {
      excluded++;
    } else if (old.status === row.status) {
      unchanged++;
    } else {
      changes.push({
        caseId: row.case_id,
        before: old.status,
        after: row.status,
        improved: rank[row.status] > rank[old.status],
      });
    }
  }
  return { changes, unchanged, excluded };
}
