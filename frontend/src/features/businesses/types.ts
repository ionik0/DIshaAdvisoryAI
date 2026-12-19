// Shapes for /api/businesses (backend: app/features/businesses/models.py).

export type Business = {
  business_id: string;
  name: string;
  industry: string;
  size: string;
  team_size: number;
  capital_inr: number | null;
  users: number | null;
  paying_users: number | null;
  created_at: string;
};

export type BusinessInput = {
  name: string;
  industry: string;
  size: string;
  team_size: number;
  capital_inr?: number;
  users?: number;
  paying_users?: number;
};

export type Option = { value: string; label: string };

export type FormOptions = { industries: Option[]; sizes: Option[] };
