import { apiGet, apiPost } from "@/shared/lib/api";

import type { FounderDetail, FoundersPage, PaymentCheck } from "./types";

/** One page of founders, newest first. `search` matches name or email (Clerk does the search). */
export function listFounders(search: string, offset: number): Promise<FoundersPage> {
  const params = new URLSearchParams({ offset: String(offset) });
  if (search !== "") params.set("q", search);
  return apiGet<FoundersPage>(`/api/admin/founders?${params.toString()}`);
}

export function getFounder(userId: string): Promise<FounderDetail> {
  return apiGet<FounderDetail>(`/api/admin/founders/${encodeURIComponent(userId)}`);
}

/** Ask Razorpay about one order or autopay setup; a confirmed payment is recorded. */
export function checkPayment(userId: string, orderId: string): Promise<PaymentCheck> {
  const user = encodeURIComponent(userId);
  const order = encodeURIComponent(orderId);
  return apiPost<PaymentCheck>(`/api/admin/founders/${user}/payments/${order}/check`);
}
