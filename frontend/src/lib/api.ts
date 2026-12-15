/**
 * Fetch wrapper for the PaySplit API.
 *
 * Tokens: the short-lived ACCESS token lives only in memory. The REFRESH token is kept in localStorage
 * so a reload keeps you signed in; the backend rotates it on every refresh and blacklists the old one.
 * (An httpOnly cookie would be safer, but the API and the site are on different domains, where browsers
 * increasingly block third-party cookies.) A 401 triggers one refresh + retry; if that fails you're
 * signed out.
 */

export const API_URL = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
const REFRESH_KEY = "paysplit.refresh";

let accessToken: string | null = null;
let refreshInFlight: Promise<string | null> | null = null;
let onSessionLost: () => void = () => {};

export class ApiError extends Error {
  status: number;
  code: string;
  fieldErrors: Record<string, string>;

  constructor(status: number, message: string, code = "error", fieldErrors: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.fieldErrors = fieldErrors;
  }

  static from(status: number, data: unknown): ApiError {
    const body = (data && typeof data === "object" ? data : {}) as Record<string, unknown>;
    const fieldErrors: Record<string, string> = {};
    for (const [key, value] of Object.entries(body)) {
      if (key === "detail" || key === "code") continue;
      const first = Array.isArray(value) ? value[0] : value;
      if (typeof first === "string") fieldErrors[key] = first;
    }
    const detail =
      (typeof body.detail === "string" && body.detail) ||
      fieldErrors.non_field_errors ||
      Object.values(fieldErrors)[0] ||
      defaultMessage(status);
    const code = typeof body.code === "string" ? body.code : status === 400 ? "invalid" : `http_${status}`;
    return new ApiError(status, detail, code, fieldErrors);
  }
}

function defaultMessage(status: number): string {
  if (status === 429) return "Too many attempts. Please wait a minute and try again.";
  if (status === 403) return "You don't have permission to do that.";
  if (status === 404) return "We couldn't find that.";
  if (status >= 500) return "Something went wrong on our side. Please try again.";
  return "Something went wrong. Please check your details and try again.";
}

export const session = {
  start(access: string, refresh: string) {
    accessToken = access;
    localStorage.setItem(REFRESH_KEY, refresh);
  },
  clear() {
    accessToken = null;
    localStorage.removeItem(REFRESH_KEY);
  },
  hasRefreshToken: () => Boolean(localStorage.getItem(REFRESH_KEY)),
  refreshToken: () => localStorage.getItem(REFRESH_KEY),
  onLost(handler: () => void) {
    onSessionLost = handler;
  },
};

/** One refresh at a time, shared by every request that needs it. */
function refreshAccessToken(): Promise<string | null> {
  const refresh = localStorage.getItem(REFRESH_KEY);
  if (!refresh) return Promise.resolve(null);
  refreshInFlight ??= (async () => {
    try {
      const res = await fetch(`${API_URL}/api/auth/token/refresh/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh }),
      });
      if (!res.ok) {
        session.clear(); // expired or revoked: sign out
        return null;
      }
      const data = (await res.json()) as { access: string; refresh?: string };
      accessToken = data.access;
      if (data.refresh) localStorage.setItem(REFRESH_KEY, data.refresh);
      return data.access;
    } catch {
      return null; // network problem: keep the session, the request will report it
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

type RequestOptions = {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  auth?: boolean;
  signal?: AbortSignal;
};

export async function api<T>(path: string, { method = "GET", body, auth = true, signal }: RequestOptions = {}): Promise<T> {
  const send = (token: string | null) =>
    fetch(`${API_URL}${path}`, {
      method,
      signal,
      headers: {
        Accept: "application/json",
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });

  let res: Response;
  try {
    if (auth && !accessToken) await refreshAccessToken();
    res = await send(auth ? accessToken : null);
    if (auth && res.status === 401) {
      const token = await refreshAccessToken();
      if (!token) {
        if (!session.hasRefreshToken()) onSessionLost();
        throw new ApiError(401, "Your session has ended. Please sign in again.", "not_authenticated");
      }
      res = await send(token);
    }
  } catch (err) {
    if (err instanceof ApiError || (err instanceof DOMException && err.name === "AbortError")) throw err;
    throw new ApiError(0, "We can't reach PaySplit right now. Check your connection and try again.", "network_error");
  }

  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw ApiError.from(res.status, data);
  return data as T;
}

/** Message to show for any thrown value. */
export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return "Something went wrong. Please try again.";
}


/** Download a file (e.g. a PDF) from an authenticated endpoint and save it with the given name. */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const send = (token: string | null) =>
    fetch(`${API_URL}${path}`, { headers: { Accept: "application/pdf, application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) } });
  let res: Response;
  try {
    if (!accessToken) await refreshAccessToken();
    res = await send(accessToken);
    if (res.status === 401) {
      const token = await refreshAccessToken();
      if (!token) {
        if (!session.hasRefreshToken()) onSessionLost();
        throw new ApiError(401, "Your session has ended. Please sign in again.", "not_authenticated");
      }
      res = await send(token);
    }
  } catch (err) {
    if (err instanceof ApiError) throw err;
    throw new ApiError(0, "We can't reach PaySplit right now. Check your connection and try again.", "network_error");
  }
  if (!res.ok) throw ApiError.from(res.status, await res.json().catch(() => null));
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
