// Events streamed by POST /api/sessions/{chat_id}/ask (backend: app/features/boardroom/service.py
// and app/features/verdicts/models.py).

export type VerdictKind = "viable" | "viable_with_conditions" | "not_viable";

// The parts of a verdict the founder sees (an earlier answer comes back with only these).
export type VerdictShown = {
  verdict: VerdictKind;
  answer: string;
  conditions: string[];
  next_steps: string[];
  risks: string[];
  assumptions: string[];
  pivots: string[];
  follow_up: string | null;
  confidence: "low" | "medium" | "high";
};

// The live verdict from the stream also carries a short summary (for memory).
export type Verdict = VerdictShown & { summary: string };

export type Calculation = {
  name: string;
  status: string;
  value: string | null; // a Decimal sent as text
  unit: string;
  formula: string;
  message: string;
};

export type VerdictEvent = {
  verdict: Verdict;
  message_id: string;
  verdict_id: string;
  agents: string[];
  calculations: Calculation[];
};

// What the verdict view needs: a live verdict event, or an earlier answer.
export type AnswerView = {
  verdict: VerdictShown;
  agents: string[];
  calculations: Calculation[];
};

export type Step = { text: string; done: boolean };

// Helpful or Wrong under an answer (backend: app/features/verdicts/models.py).
export type FeedbackChoice = "helpful" | "wrong";

// One earlier answer of a session (GET /api/sessions/{chat_id}/verdicts), shown again in full.
export type StoredAnswer = {
  verdict_id: string;
  message_id: string; // the board message this answer belongs to
  feedback: FeedbackChoice | null; // null: not chosen yet
  verdict: VerdictShown | null; // null: the stored verdict can't be read; show the text only
  agents: string[]; // empty for an answer copied into a branch
  calculations: Calculation[];
};

export type FeedbackSaved = { verdict_id: string; feedback: FeedbackChoice };
