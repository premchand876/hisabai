/** API client. Access token lives in memory ONLY (never localStorage).
 *  Refresh token is an HttpOnly cookie handled by the browser. */
const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "/api/v1";

let accessToken: string | null = null;
export const setAccessToken = (t: string | null) => { accessToken = t; };
export const getAccessToken = () => accessToken;

export class ApiError extends Error {
  status: number; code: string;
  constructor(status: number, code: string, message: string) {
    super(message); this.status = status; this.code = code;
  }
}

let refreshPromise: Promise<boolean> | null = null;
export async function tryRefresh(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const res = await fetch(`${BASE}/auth/refresh`, { method: "POST", credentials: "include" });
        if (!res.ok) { setAccessToken(null); return false; }
        const data = await res.json();
        setAccessToken(data.access_token);
        return true;
      } catch { return false; } finally { refreshPromise = null; }
    })();
  }
  return refreshPromise;
}

export async function api<T>(path: string, options: RequestInit = {}, retry = true): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...(options.headers ?? {}),
    },
  });
  if (res.status === 401 && retry && !path.startsWith("/auth/")) {
    if (await tryRefresh()) return api<T>(path, options, false);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new ApiError(res.status, data?.error?.code ?? "ERROR",
                       data?.error?.message ?? "Something went wrong. Try again.");
  }
  return data as T;
}

export interface User {
  id: string; email: string; full_name: string; preferred_language: string;
  is_active: boolean;
  email_verified_at: string | null; last_login_at: string | null;
}
export interface Business {
  id: string; name: string; business_type: string; email: string | null;
  phone: string | null; address: string | null; currency_code: string;
  timezone: string; preferred_language: string; is_active: boolean;
}
export interface Membership {
  membership_id: string; role: string; permissions: string[]; status: string;
  business: Business;
}
export interface AuthResponse {
  access_token: string; token_type: string; active_business_id: string | null;
  user: User; dev_verification_token: string | null;
}

/** Multipart upload with progress (XHR; fetch has no upload progress). */
export function apiUpload<T>(path: string, file: File,
                             onProgress?: (pct: number) => void,
                             retry = true): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${BASE}${path}`);
    xhr.withCredentials = true;
    if (accessToken) xhr.setRequestHeader("Authorization", `Bearer ${accessToken}`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = async () => {
      let data: any = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* keep {} */ }
      if (xhr.status === 401 && retry && await tryRefresh()) {
        resolve(apiUpload<T>(path, file, onProgress, false));
        return;
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data as T);
      else reject(new ApiError(xhr.status, data?.error?.code ?? "ERROR",
                               data?.error?.message ?? "Upload failed. Try again."));
    };
    xhr.onerror = () => reject(new ApiError(0, "NETWORK", "Upload failed — check your connection."));
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

/** Authenticated file download (reports export, invoice PDF). */
export async function apiDownload(path: string, options: RequestInit = {},
                                  retry = true): Promise<string> {
  const res = await fetch(`${BASE}${path}`, {
    ...options, credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...(options.headers ?? {}),
    },
  });
  if (res.status === 401 && retry && await tryRefresh()) {
    return apiDownload(path, options, false);
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data?.error?.code ?? "ERROR",
                       data?.error?.message ?? "Download failed. Try again.");
  }
  const disposition = res.headers.get("content-disposition") ?? "";
  const filename = /filename="([^"]+)"/.exec(disposition)?.[1] ?? "hisabai-download";
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  URL.revokeObjectURL(url);
  return filename;
}
