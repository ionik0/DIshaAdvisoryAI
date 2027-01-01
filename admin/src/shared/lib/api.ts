// Calls to the admin backend. Every feature uses these, so they live in shared/.
//
// The browser calls /api/... on this Next.js server, which forwards it to the admin backend
// (next.config.ts). Every call carries the admin's Clerk session token, which the backend checks
// against its admin list. For local testing without Clerk, NEXT_PUBLIC_DEV_SIGN_IN=true sends the
// development token "dev" instead; the backend accepts it only with DEV_SIGN_IN=true and refuses
// it in production. Same as frontend/src/shared/lib/api.ts, without the parts the admin site
// doesn't use.

const DEV_TOKEN = "dev";
export const DEV_SIGN_IN = process.env.NEXT_PUBLIC_DEV_SIGN_IN === "true";

// Where session tokens come from. The auth feature sets it to Clerk's getToken once Clerk has
// loaded. Clerk keeps tokens short-lived and refreshes them, so one is asked for on every call.
type TokenSource = () => Promise<string | null>;
let tokenSource: TokenSource | null = null;

export function setTokenSource(source: TokenSource | null): void {
  tokenSource = source;
}

/** A refused request. `message` is the backend's `detail`, safe to show. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;

  constructor(status: number, code: string, message: string, requestId: string | null) {
    super(message);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

/** The Authorization header, or none when signed out (the backend then answers 401). */
async function authHeaders(): Promise<Record<string, string>> {
  if (DEV_SIGN_IN) return { Authorization: `Bearer ${DEV_TOKEN}` };
  const token = tokenSource ? await tokenSource() : null;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function toError(response: Response): Promise<ApiError> {
  let detail = `Request failed (${response.status}).`;
  let code = "error";
  let requestId: string | null = null;
  try {
    const body = await response.json();
    // 422 answers list the bad fields; everything else carries one sentence.
    if (typeof body.detail === "string") {
      detail = body.detail;
    } else if (Array.isArray(body.detail)) {
      detail = "Some of what you typed is not allowed. Check it and try again.";
    }
    if (typeof body.code === "string") code = body.code;
    if (typeof body.request_id === "string") requestId = body.request_id;
  } catch {
    // Not JSON (for example the backend is not running): keep the general message.
  }
  return new ApiError(response.status, code, detail, requestId);
}

export async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(path, { headers: await authHeaders(), cache: "no-store" });
  if (!response.ok) throw await toError(response);
  return (await response.json()) as T;
}

/** POST with an empty JSON body (the backend wants a body on every POST). */
export async function apiPost<T>(path: string, body: object = {}): Promise<T> {
  const response = await fetch(path, {
    method: "POST",
    headers: { ...(await authHeaders()), "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw await toError(response);
  return (await response.json()) as T;
}

/** The message to show for any error thrown by the functions above. */
export function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Please sign in to see this.";
    // The backend answers 404 to anyone not on the admin list, so this page can't tell
    // "not an admin" from "no such page". Say both.
    if (error.status === 404 && error.code === "not_found" && error.message === "Not found.") {
      return "Not found. If this should work, check that your account is on the admin list.";
    }
    return error.requestId ? `${error.message} (request ${error.requestId})` : error.message;
  }
  return "Could not reach the server. Is the admin backend running?";
}

/** A date and time from the backend (UTC) shown in India time, e.g. "24 Dec 2026, 4:05 pm". */
export function showDateTime(value: string | null): string {
  if (value === null) return "-";
  return new Date(value).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

/** A day with no time (YYYY-MM-DD), e.g. "24 Dec 2026". */
export function showDay(value: string | null): string {
  if (value === null) return "-";
  const [year, month, day] = value.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-IN", {
    timeZone: "UTC",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}
