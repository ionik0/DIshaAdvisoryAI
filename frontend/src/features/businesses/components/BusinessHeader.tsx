"use client";

// Name and details of one business. Also marks it as the business on screen, so the left menu
// lists its sessions.

import { useMarkCurrentBusiness } from "@/shared/lib/currentBusiness";
import { rupees } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { getBusiness, getFormOptions } from "../api";
import { type Labels, labelsFrom } from "../labels";
import type { Business } from "../types";

function details(business: Business, labels: Labels): string[] {
  const parts = [labels.industry(business.industry), labels.size(business.size), `team of ${business.team_size}`];
  if (business.capital_inr !== null) parts.push(`capital ${rupees(business.capital_inr)}`);
  if (business.users !== null) parts.push(`${business.users} users`);
  if (business.paying_users !== null) parts.push(`${business.paying_users} paying`);
  return parts;
}

export function BusinessHeader({ businessId }: { businessId: string }) {
  const { data, error, loading } = useLoad(`business:${businessId}`, () => getBusiness(businessId));
  const options = useLoad("business-form-options", getFormOptions);
  useMarkCurrentBusiness(data ? data.business_id : null);
  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;

  return (
    <header>
      <p className="eyebrow mb-4">Business</p>
      <h1 className="mb-3 text-4xl md:text-6xl">{data.name}</h1>
      <ul className="flex list-none flex-wrap gap-x-5 gap-y-1 pl-0! text-muted-foreground">
        {details(data, labelsFrom(options.data)).map((part) => (
          <li key={part} className="mt-0!">{part}</li>
        ))}
      </ul>
    </header>
  );
}
