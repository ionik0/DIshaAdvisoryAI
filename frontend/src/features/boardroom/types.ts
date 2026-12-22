// Events streamed by POST /api/sessions/{chat_id}/ask (backend: app/features/boardroom/service.py
// and app/features/verdicts/models.py).

export type VerdictKind = "viable" | "viable_with_conditions" | "not_viable";

export type Verdict = {
  verdict: VerdictKind;
  answer: string;
  conditions: string[];
  next_steps: string[];
  risks: string[];
  assumptions: string[];
  pivots: string[];
  follow_up: string | null;
  confidence: "low" | "medium" | "high";
  summary: string;
};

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

export type Step = { text: string; done: boolean };

// Helpful or Wrong under an answer (backend: app/features/verdicts/models.py).
export type FeedbackChoice = "helpful" | "wrong";

export type AnswerFeedback = {
  verdict_id: string;
  message_id: string; // the board message this answer belongs to
  feedback: FeedbackChoice | null; // null: not chosen yet
};

export type FeedbackSaved = { verdict_id: string; feedback: FeedbackChoice };
