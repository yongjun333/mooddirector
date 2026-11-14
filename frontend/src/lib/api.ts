// Talks to the 나엔터 backend. Every call except login carries our access token.
import * as SecureStore from "expo-secure-store";

import { isWeb } from "./platform";

// The web build is served by the backend itself, so it talks to its own origin unless told otherwise.
export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? (isWeb ? "" : "http://localhost:8000")).replace(/\/$/, "");
const TOKEN_KEY = "naent.token";

let token: string | null = null;
let onLoggedOut: (() => void) | null = null;

// SecureStore has no web version; the browser build keeps the token in localStorage (wrapped: it can throw).
const store = {
  get: async (): Promise<string | null> => {
    if (!isWeb) return SecureStore.getItemAsync(TOKEN_KEY);
    try { return window.localStorage.getItem(TOKEN_KEY); } catch { return null; }
  },
  set: async (v: string) => {
    if (!isWeb) return SecureStore.setItemAsync(TOKEN_KEY, v);
    try { window.localStorage.setItem(TOKEN_KEY, v); } catch { /* private mode: stays logged in for this tab only */ }
  },
  remove: async () => {
    if (!isWeb) return SecureStore.deleteItemAsync(TOKEN_KEY);
    try { window.localStorage.removeItem(TOKEN_KEY); } catch { /* nothing stored */ }
  },
};

export async function loadToken(): Promise<string | null> {
  token = token ?? (await store.get());
  return token;
}

export async function saveToken(t: string | null): Promise<void> {
  token = t;
  if (t) await store.set(t);
  else await store.remove();
}

export function setLoggedOutHandler(fn: () => void) {
  onLoggedOut = fn;
}

export function authHeaders(): Record<string, string> {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === "string" ? detail : `request failed (${status})`);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let r: Response;
  try {
    r = await fetch(API_URL + path, { ...init, headers: { ...authHeaders(), ...(init.headers ?? {}) } });
  } catch {
    throw new ApiError(0, "서버에 연결할 수 없어요. 주소와 인터넷을 확인해줘.");
  }
  const body = r.status === 204 ? null : await r.json().catch(() => null);
  if (r.status === 401 && path !== "/v1/auth/login") {
    await saveToken(null);
    onLoggedOut?.();
  }
  if (!r.ok) throw new ApiError(r.status, body?.detail ?? null);
  return body as T;
}

function form(fields: Record<string, string>): FormData {
  const fd = new FormData();
  for (const [k, v] of Object.entries(fields)) fd.append(k, v);
  return fd;
}

// ---- types (mirror backend responses) ------------------------------------------------------------

export type Me = {
  id: string;
  nickname: string;
  streak: number;
  stage: "trainee" | "rookie" | "rising" | "star";
  age_verified: boolean;
  min_age: number;
  feedback_enabled: boolean;
};

export type FeedbackCard = { headline: string; good: string[]; fix: string; next_shot: string };

export type Checkin = {
  id: string;
  date: string;
  goal: string;
  verdict: "ok" | "retake";
  retake_reason: string | null;
  message: string | null;
  feedback: FeedbackCard | null;
  feedback_status: string | null;
  photo_url: string | null;
  streak?: number;
};

export type Swatch = { name: string; accent: string; dark: string; light: string };

export type ConceptBook = {
  id: string;
  version: number;
  status: "test" | "active" | "archived";
  review_at: string;
  content: { keep: string[]; avoid: string[]; topics: string[]; growth?: string; beauty_level: string };
  mood: { id: string; name: string; line: string };
  genre: { id: string; name: string };
  beauty: { id: string; name: string; focus: string };
  theme: Swatch;
  growth?: { label: string; habits: string[]; show_now: string };
};

// ---- calls -------------------------------------------------------------------------------------------

export async function login(nickname: string): Promise<void> {
  // Dev login (AUTH_DEV=1 on the server) until Kakao sign-in is wired into the app.
  const r = await request<{ access_token: string }>("/v1/auth/login", {
    method: "POST",
    body: form({ provider: "dev", token: nickname.trim().toLowerCase(), nickname: nickname.trim() }),
  });
  await saveToken(r.access_token);
}

export const getMe = () => request<Me>("/v1/me");

export const verifyAge = (birthdate: string) =>
  request<{ age_verified: boolean }>("/v1/me/age", { method: "POST", body: form({ birthdate }) });

export const listCheckins = () => request<{ checkins: Checkin[]; streak: number }>("/v1/me/checkins?limit=10");

export type Shot = { uri: string; mimeType?: string | null; fileName?: string | null };

export async function createCheckin(shots: Shot[], goal: string): Promise<Checkin> {
  const fd = new FormData();
  for (const [i, s] of shots.entries()) {
    const name = s.fileName ?? `shot${i + 1}.jpg`;
    const type = s.mimeType ?? "image/jpeg";
    if (isWeb) {
      // In the browser the picked file is a blob: URL; send the real bytes.
      fd.append("files", await (await fetch(s.uri)).blob(), name);
    } else {
      // React Native's FormData takes a { uri, name, type } object for files.
      fd.append("files", { uri: s.uri, name, type } as unknown as Blob);
    }
  }
  fd.append("goal", goal);
  return request<Checkin>("/v1/me/checkins", { method: "POST", body: fd });
}

export async function getConceptBook(): Promise<ConceptBook | null> {
  try {
    return await request<ConceptBook>("/v1/me/conceptbook");
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }
}

export const deleteAccount = () => request<null>("/v1/me", { method: "DELETE" });

export const photoSource = (path: string) => ({ uri: API_URL + path, headers: authHeaders() });

/** Web images cannot send our auth header, so fetch the photo and hand the <Image> a local blob: URL. */
export async function photoBlobUrl(path: string): Promise<string> {
  const r = await fetch(API_URL + path, { headers: authHeaders() });
  if (!r.ok) throw new ApiError(r.status, null);
  return URL.createObjectURL(await r.blob());
}
