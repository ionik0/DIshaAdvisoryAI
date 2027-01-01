import { apiGet } from "@/shared/lib/api";

export type Day = {
  day: string;
  answered: number;
  clarified: number;
  failed: number;
  interrupted: number;
  busy: number;
  helpful: number;
  wrong: number;
  calls: number;
  tokens: number;
  elapsed_ms: number;
};

export type Snapshot = {
  generated: string;
  revision: string;
  passed: number;
  failed: number;
  skipped: number;
  incomplete: boolean;
  components?: Components;
  cases: {
    id: string;
    status: "pass" | "fail" | "review" | "untested";
    source: string;
  }[];
};

export type Components = Partial<Record<"specialists" | "answers" | "retrieval" | "app", {
  passed: number;
  failed: number;
  skipped: number;
  failed_checks: string[];
}>>;

export type Dashboard = {
  checked: string;
  snapshot: Snapshot | null;
  report_state: "available" | "missing" | "invalid";
  monitoring: "available" | "unconfigured" | "unavailable";
  days: Day[];
  offline_run?: { generated: string; components: Components } | null;
  live_run?: { generated: string; passed: number; failed: number; review: number;
    total: number; status: string } | null;
};

export function getEvaluations() {
  return apiGet<Dashboard>("/api/admin/evaluations");
}
