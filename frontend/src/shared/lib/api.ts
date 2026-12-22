// Calls to the backend. Every feature uses these, so they live in shared/.
//
// The browser calls /api/... on this Next.js server, which forwards it to the backend
// (next.config.ts). Every call carries the founder's Clerk session token, which the backend
// checks. For local testing without Clerk, NEXT_PUBLIC_DEV_SIGN_IN=true sends the development
// token "dev" instead; the backend accepts it only with DEV_SIGN_IN=true and refuses it in
// production.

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
      detail = "Some fields are not valid. Check the form and try again.";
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

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(path, {
    method: "POST",
    headers: { ...(await authHeaders()), "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
  });
  if (!response.ok) throw await toError(response);
  if (response.status === 204) return undefined as T; // done, nothing to read
  return (await response.json()) as T;
}

/**
 * POST and read a stream of server-sent events. Calls `onEvent` once per event, in order.
 * Events are separated by a blank line; each has an `event:` line and a `data:` line (JSON).
 */
export async function apiStream(
  path: string,
  body: unknown,
  onEvent: (name: string, data: unknown) => void,
): Promise<void> {
  const response = await fetch(path, {
    method: "POST",
    headers: { ...(await authHeaders()), "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok || response.body === null) throw await toError(response);

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
    let end = buffer.indexOf("\n\n");
    while (end !== -1) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      handleBlock(block, onEvent);
      end = buffer.indexOf("\n\n");
    }
  }
}

function handleBlock(block: string, onEvent: (name: string, data: unknown) => void): void {
  let name = "message";
  let data = "";
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) name = line.slice(6).trim();
    if (line.startsWith("data:")) data += line.slice(5).trim();
  }
  if (data === "") return;
  onEvent(name, JSON.parse(data));
}

/** The message to show for any error thrown by the functions above. */
export function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Please sign in to see this.";
    return error.requestId ? `${error.message} (request ${error.requestId})` : error.message;
  }
  return "Could not reach the server. Is the backend running?";
}
