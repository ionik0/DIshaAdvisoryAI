// Shapes returned by the backend's quick questions feature.

export type QuickAnswerKind = "sources" | "general" | "fixed";

export type Citation = {
  label: string;
  name: string;
  url: string; // "" or an https address (checked by the backend)
};

export type QuickAnswer = {
  kind: QuickAnswerKind;
  answer: string;
  citations: Citation[];
};
