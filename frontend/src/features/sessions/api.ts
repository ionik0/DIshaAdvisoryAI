import { apiGet, apiPost } from "@/shared/lib/api";

import type { Session, SessionWithMessages } from "./types";

export function listSessions(businessId: string): Promise<Session[]> {
  return apiGet<Session[]>(`/api/businesses/${encodeURIComponent(businessId)}/sessions`);
}

export function startSession(businessId: string, title: string): Promise<Session> {
  const body = title.trim() === "" ? {} : { title };
  return apiPost<Session>(`/api/businesses/${encodeURIComponent(businessId)}/sessions`, body);
}

export function getSession(chatId: string): Promise<SessionWithMessages> {
  return apiGet<SessionWithMessages>(`/api/sessions/${encodeURIComponent(chatId)}`);
}
