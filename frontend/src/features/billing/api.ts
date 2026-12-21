import { apiGet, apiPost } from "@/shared/lib/api";

import type { Checkout, MyPlan, Order } from "./types";

export function getMyPlan(): Promise<MyPlan> {
  return apiGet<MyPlan>("/api/billing/me");
}

/** Start buying a plan. The price is not sent: the backend sets it. */
export function buyPlan(
  plan: string,
  collegeCode: string,
  replaceCurrent: boolean,
): Promise<Checkout> {
  return apiPost<Checkout>("/api/billing/orders", {
    plan,
    college_code: collegeCode === "" ? null : collegeCode,
    replace_current: replaceCurrent,
  });
}

export function buyTokens(token: string, quantity: number): Promise<Checkout> {
  return apiPost<Checkout>("/api/billing/tokens", { token, quantity });
}

export function checkOrder(orderId: string): Promise<Order> {
  return apiPost<Order>(`/api/billing/orders/${encodeURIComponent(orderId)}/check`, {});
}

export function cancelAutopay(): Promise<void> {
  return apiPost<void>("/api/billing/autopay/cancel", {});
}

/** Go and pay. Only ever to an https:// page. */
export function openPayment(checkout: Checkout): void {
  if (!checkout.payment_url.startsWith("https://")) throw new Error("unexpected payment address");
  // Autopay: our own page first, which opens Razorpay in a new tab and waits for the payment.
  const next = checkout.comes_back ? checkout.payment_url : `/plans/paid/${checkout.order_id}`;
  window.location.assign(next);
}
