"use client";

// Name and details of one business.

import { rupees } from "@/shared/lib/format";
import { useLoad } from "@/shared/lib/useLoad";
import { ErrorLine, Loading } from "@/shared/ui/Status";

import { getBusiness } from "../api";

export function BusinessHeader({ businessId }: { businessId: string }) {
  const { data, error, loading } = useLoad(`business:${businessId}`, () => getBusiness(businessId));
  if (loading && !data) return <Loading />;
  if (error) return <ErrorLine text={error} />;
  if (!data) return null;

  return (
    <>
      <h1>{data.name}</h1>
      <p className="muted">
        {data.industry}, {data.size}, team of {data.team_size}
        {data.capital_inr !== null && `, capital ${rupees(data.capital_inr)}`}
        {data.users !== null && `, ${data.users} users`}
        {data.paying_users !== null && `, ${data.paying_users} paying`}
      </p>
    </>
  );
}
