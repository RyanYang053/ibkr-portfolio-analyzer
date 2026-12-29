import { getRuntime } from "./runtime";

/** An error whose message can be shown to the user as it is. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly code?: string,
    readonly nextStep?: string,
  ) {
    super(message);
  }
}

/** File name of a recorded response in the static demo. scripts/build_pages.py uses the same rule. */
export function demoFile(path: string): string {
  return `${path.replace(/^\//, "").replace(/[^A-Za-z0-9]+/g, "-")}.json`;
}

function toError(status: number, body: unknown): ApiError {
  const detail = body && typeof body === "object" && "detail" in body ? (body as { detail: unknown }).detail : body;
  if (typeof detail === "string" && detail) return new ApiError(status, detail);
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: string; loc?: unknown[] } | undefined;
    const field = first?.loc?.at(-1);
    return new ApiError(status, first?.msg ? `${field ? `${String(field)}: ` : ""}${first.msg}` : `Error ${status}`);
  }
  if (detail && typeof detail === "object") {
    const { message, code, next_step } = detail as Record<string, string | undefined>;
    if (message) return new ApiError(status, message, code, next_step);
  }
  return new ApiError(status, `The request failed (${status}).`);
}

export async function request<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const runtime = getRuntime();
  if (!runtime) throw new ApiError(0, "The local app is not running.", "NOT_RUNNING");
  const { json, ...options } = init;
  const headers = new Headers(options.headers);
  let url = `${runtime.apiBaseUrl}${path}`;
  if (runtime.mode === "static") {
    if (options.method && options.method !== "GET") throw new ApiError(501, "This needs the app on your own computer.", "STATIC_DEMO");
    url = `${runtime.apiBaseUrl}/${demoFile(path)}`;
  } else {
    headers.set("X-Local-Session", runtime.sessionToken);
  }
  if (json !== undefined) {
    headers.set("Content-Type", "application/json");
    options.body = JSON.stringify(json);
  }
  let response: Response;
  try {
    response = await fetch(url, { ...options, headers, cache: runtime.mode === "static" ? "default" : "no-store" });
  } catch {
    throw new ApiError(0, "The local app did not answer. Is it still running?", "NOT_RUNNING");
  }
  if (!response.ok) throw toError(response.status, await response.json().catch(() => null));
  return (await response.json()) as T;
}

export function withQuery(path: string, params: Record<string, string | number | boolean | undefined | null>): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) if (value !== undefined && value !== null) query.set(name, String(value));
  const text = query.toString();
  return text ? `${path}?${text}` : path;
}

export async function download(path: string, filename: string): Promise<void> {
  const runtime = getRuntime();
  if (!runtime) throw new ApiError(0, "The local app is not running.", "NOT_RUNNING");
  const target = runtime.mode === "static" ? `${runtime.apiBaseUrl}/${filename}` : `${runtime.apiBaseUrl}${path}`;
  const response = await fetch(target, { headers: { "X-Local-Session": runtime.sessionToken } });
  if (!response.ok) throw toError(response.status, await response.json().catch(() => null));
  saveBlob(await response.blob(), filename);
}

export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = Object.assign(document.createElement("a"), { href: url, download: filename });
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
