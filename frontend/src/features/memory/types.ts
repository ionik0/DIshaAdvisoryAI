// Shapes for /api/businesses/{business_id}/facts (backend: app/features/memory/models.py).

export type Fact = {
  fact_id: string;
  kind: string;
  label: string;
  value: string;
  status: "pending" | "confirmed" | "rejected" | "replaced";
  created_at: string;
};

export type Facts = { confirmed: Fact[]; pending: Fact[] };
