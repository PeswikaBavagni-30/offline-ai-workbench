/** "/api" by default: same site as the page (Vite dev proxy / Caddy in production). */
export const API_URL = (import.meta.env.VITE_API_URL || "/api").replace(/\/+$/, "");
const API_KEY_STORAGE = "offline-ai-workbench.api-key";

function readStoredApiKey(): string {
  try {
    return localStorage.getItem(API_KEY_STORAGE) || "";
  } catch {
    return "";
  }
}

let currentApiKey = readStoredApiKey();

// Sign-in uses an HttpOnly cookie set by the backend. JavaScript never sees the
// session token, so an injected script can't steal it.

/** Fired when the server rejects our session, so the app can show the sign-in screen. */
export const UNAUTHORIZED_EVENT = "workbench:unauthorized";

export function getApiKey(): string {
  return currentApiKey;
}

export function setApiKey(key: string): void {
  currentApiKey = key.trim();
  try {
    if (currentApiKey) localStorage.setItem(API_KEY_STORAGE, currentApiKey);
    else localStorage.removeItem(API_KEY_STORAGE);
  } catch {
    /* storage unavailable (private mode): keep the key for this session only */
  }
}

// JSON bodies from the backend; each endpoint's shape is documented in backend/main.py.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type ApiData = any;

type ValidationIssue = { loc?: (string | number)[]; msg?: string };

/** Turn any FastAPI error body (string detail, validation list, message) into text. */
function errorMessage(data: { detail?: unknown; message?: unknown }, status: number): string {
  if (typeof data.detail === "string") return data.detail;
  if (Array.isArray(data.detail)) {
    return (data.detail as ValidationIssue[])
      .map((e) => `${(e.loc || []).slice(1).join(".") || "input"}: ${e.msg}`)
      .join("; ");
  }
  if (typeof data.message === "string") return data.message;
  if (status === 401) return "The backend requires an access key. Add it in Settings.";
  return `Request failed (HTTP ${status}).`;
}

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (currentApiKey) headers.set("X-API-Key", currentApiKey);
  // CSRF guard: the backend rejects state-changing requests without this header.
  headers.set("X-Requested-With", "workbench");
  if (init.body && typeof init.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...init, headers, credentials: "include" });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new Error(`Cannot reach the backend at ${API_URL}. Is the server running?`, { cause: error });
  }
  if (!response.ok) {
    let data: ApiData = {};
    try {
      data = await response.json();
    } catch {
      /* non-JSON error body */
    }
    if (response.status === 401 && !path.startsWith("/auth/") && data.detail === "Please sign in.") {
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    throw new Error(errorMessage(data, response.status));
  }
  return response;
}

/** fetch() wrapper: adds the API key, parses JSON and throws readable errors. */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<ApiData> {
  const response = await send(path, init);
  try {
    return await response.json();
  } catch {
    return {};
  }
}

export function postJson(path: string, body: unknown, signal?: AbortSignal): Promise<ApiData> {
  return apiFetch(path, { method: "POST", body: JSON.stringify(body), signal });
}

/** POST and read a streamed text response, calling onText with the full text so far. */
export async function streamText(
  path: string,
  body: unknown,
  onText: (text: string) => void,
  signal?: AbortSignal,
): Promise<{ text: string; headers: Headers }> {
  const response = await send(path, { method: "POST", body: JSON.stringify(body), signal });
  const reader = response.body?.getReader();
  if (!reader) {
    const text = await response.text();
    onText(text);
    return { text, headers: response.headers };
  }
  const decoder = new TextDecoder();
  let text = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    text += decoder.decode(value, { stream: true });
    onText(text);
  }
  text += decoder.decode();
  onText(text);
  return { text, headers: response.headers };
}

/** POST and read newline-delimited JSON events (used by the auto-build pipeline). */
export async function streamEvents(
  path: string,
  body: unknown,
  onEvent: (event: ApiData) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await send(path, { method: "POST", body: JSON.stringify(body), signal });
  const reader = response.body?.getReader();
  if (!reader) throw new Error("Streaming is not supported by this browser.");
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let newline = buffer.indexOf("\n");
    while (newline >= 0) {
      const line = buffer.slice(0, newline).trim();
      buffer = buffer.slice(newline + 1);
      if (line) onEvent(JSON.parse(line));
      newline = buffer.indexOf("\n");
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer));
}

export function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

export function errorText(error: unknown, fallback = "Something went wrong."): string {
  return error instanceof Error ? error.message : fallback;
}
