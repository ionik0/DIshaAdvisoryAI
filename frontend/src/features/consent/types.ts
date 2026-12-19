// Shapes for GET and POST /api/consent (backend: app/features/consent/models.py).

export type ConsentNotice = {
  version: string;
  draft: boolean;
  storage: string;
  disclaimer: string;
  anonymised_use: string;
};

export type ConsentStatus = {
  notice: ConsentNotice;
  accepted: boolean;
  anonymised_use: boolean;
  accepted_at: string | null;
};

export type ConsentInput = {
  version: string;
  accept_storage: boolean;
  accept_disclaimer: boolean;
  anonymised_use: boolean;
};
