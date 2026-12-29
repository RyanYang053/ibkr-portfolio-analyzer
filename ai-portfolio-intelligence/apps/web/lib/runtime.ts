/** Where the API is and how this copy of the UI was started. */

export type Mode = "demo" | "standalone" | "desktop" | "static";

export type Runtime = { apiBaseUrl: string; sessionToken: string; mode?: Mode };

declare global {
  interface Window {
    __DESKTOP_RUNTIME__?: Runtime;
    __TAURI_INTERNALS__?: unknown;
  }
}

export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";
const STATIC_DEMO = process.env.NEXT_PUBLIC_STATIC_DEMO === "1";
const STORAGE_KEY = "__DESKTOP_RUNTIME__";

export const inDesktopShell = (): boolean => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

/** The desktop shell injects its runtime on the first page only, so it is kept for the session. */
function storedRuntime(): Runtime | null {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? "null") as Runtime | null;
    return parsed && parsed.apiBaseUrl.startsWith("http://127.0.0.1:") ? parsed : null;
  } catch {
    return null;
  }
}

export function getRuntime(): (Runtime & { mode: Mode }) | null {
  if (typeof window === "undefined") return null;
  if (STATIC_DEMO) return { apiBaseUrl: `${BASE_PATH}/demo-api`, sessionToken: "", mode: "static" };
  const injected = window.__DESKTOP_RUNTIME__ ?? storedRuntime();
  if (injected) return { ...injected, mode: injected.mode ?? "desktop" };
  if (process.env.NODE_ENV === "development") return { apiBaseUrl: "/api", sessionToken: "cookie", mode: "demo" };
  return null;
}
