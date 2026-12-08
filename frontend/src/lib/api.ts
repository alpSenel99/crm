import createClient, { type Middleware } from "openapi-fetch";
import type { components, paths } from "./api-types";

export type Schemas = components["schemas"];

/**
 * Erişim jetonu yalnızca bellekte tutulur (localStorage'a yazılmaz).
 * Sayfa yenilendiğinde httpOnly çerezdeki yenileme jetonu ile /auth/refresh çağrılır.
 */
let accessToken: string | null = null;
let refreshing: Promise<string | null> | null = null;
const listeners = new Set<(token: string | null) => void>();

export function getAccessToken() {
  return accessToken;
}

export function setAccessToken(token: string | null) {
  accessToken = token;
  listeners.forEach((fn) => fn(token));
}

export function onTokenChange(fn: (token: string | null) => void) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function refreshAccessToken(): Promise<string | null> {
  refreshing ??= fetch("/api/v1/auth/refresh", { method: "POST", credentials: "same-origin" })
    .then(async (r) => {
      if (!r.ok) return null;
      const body = (await r.json()) as { access_token: string };
      return body.access_token;
    })
    .catch(() => null)
    .then((token) => {
      setAccessToken(token);
      return token;
    })
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

const NO_RETRY = ["/api/v1/auth/login", "/api/v1/auth/refresh", "/api/v1/auth/login/mfa"];
const retried = new WeakSet<Request>();

const authMiddleware: Middleware = {
  onRequest({ request }) {
    if (accessToken) request.headers.set("Authorization", `Bearer ${accessToken}`);
    return request;
  },
  async onResponse({ request, response }) {
    const path = new URL(request.url).pathname;
    if (response.status !== 401 || NO_RETRY.includes(path) || retried.has(request)) return response;
    const token = await refreshAccessToken();
    if (!token) return response;
    const retry = new Request(request, { headers: new Headers(request.headers) });
    retry.headers.set("Authorization", `Bearer ${token}`);
    retried.add(retry);
    return fetch(retry);
  },
};

export const api = createClient<paths>({ baseUrl: "", credentials: "same-origin" });
api.use(authMiddleware);

type Detail =
  | string
  | { code?: string; message?: string; errors?: string[] }
  | { loc?: (string | number)[]; msg: string; type?: string; ctx?: Record<string, unknown> }[];

/** Pydantic doğrulama hatalarını Türkçe, kullanıcıya dönük cümlelere çevirir. */
function validationMessage(d: { msg: string; type?: string; ctx?: Record<string, unknown> }) {
  const t = d.type ?? "";
  if (t === "missing") return "zorunlu alan";
  if (t === "value_error" && /email/i.test(d.msg)) return "geçerli bir e-posta adresi girin";
  if (t === "string_too_short") return `en az ${d.ctx?.min_length ?? ""} karakter olmalı`;
  if (t === "string_too_long") return `en fazla ${d.ctx?.max_length ?? ""} karakter olabilir`;
  if (t.startsWith("int") || t.startsWith("float")) return "sayı olmalı";
  if (t.startsWith("uuid")) return "geçersiz kimlik";
  if (t.startsWith("date")) return "geçersiz tarih";
  if (t === "enum" || t === "literal_error") return "izin verilen değerlerden biri olmalı";
  if (t === "value_error") return d.msg.replace(/^Value error, /, "");
  return "geçersiz değer";
}

const FIELD_TR: Record<string, string> = {
  email: "E-posta",
  password: "Parola",
  full_name: "Ad soyad",
  phone: "Telefon",
  name: "Ad",
  code: "Kod",
};

export class ApiError extends Error {
  status: number;
  code?: string;
  errors: string[];
  constructor(status: number, detail: Detail | undefined) {
    let message = "İşlem tamamlanamadı.";
    let code: string | undefined;
    let errors: string[] = [];
    if (typeof detail === "string") message = detail;
    else if (Array.isArray(detail)) {
      errors = detail.map((d) => {
        const path = d.loc?.filter((p) => p !== "body" && p !== "query");
        const last = String(path?.at(-1) ?? "");
        const field = FIELD_TR[last] ?? path?.join(".");
        const msg = validationMessage(d);
        return field ? `${field}: ${msg}` : msg;
      });
      message = errors[0] ?? "Gönderilen bilgiler geçersiz.";
    } else if (detail) {
      code = detail.code;
      errors = detail.errors ?? [];
      message = detail.message ?? errors[0] ?? message;
    }
    if (status === 403 && typeof detail !== "string") message = "Bu işlem için yetkiniz yok.";
    super(message);
    this.status = status;
    this.code = code;
    this.errors = errors;
  }
}

/** openapi-fetch sonucunu açar: hata varsa ApiError fırlatır, yoksa veriyi döndürür. */
export async function unwrap<T>(
  promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await promise;
  if (error !== undefined || !response.ok) {
    const detail = (error as { detail?: Detail } | undefined)?.detail;
    throw new ApiError(response.status, detail);
  }
  return data as T;
}

/** Dosya indirme (CSV/XLSX) — yetkili istek atıp tarayıcıya kaydettirir. */
export async function download(path: string, fallbackName: string) {
  const doFetch = (token: string | null) =>
    fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {}, credentials: "same-origin" });
  let res = await doFetch(accessToken);
  if (res.status === 401) res = await doFetch(await refreshAccessToken());
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(res.status, body.detail);
  }
  const cd = res.headers.get("Content-Disposition") ?? "";
  const match = /filename\*=UTF-8''([^;]+)|filename="?([^";]+)"?/i.exec(cd);
  const name = match ? decodeURIComponent(match[1] ?? match[2]) : fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/** Medya dosyalarını yetkili olarak çekip nesne URL'si döndürür. */
export async function fetchBlobUrl(path: string) {
  let res = await fetch(path, { headers: { Authorization: `Bearer ${accessToken}` } });
  if (res.status === 401) {
    const t = await refreshAccessToken();
    res = await fetch(path, { headers: { Authorization: `Bearer ${t}` } });
  }
  if (!res.ok) throw new ApiError(res.status, undefined);
  return URL.createObjectURL(await res.blob());
}

/** Çok parçalı form (dosya yükleme) gibi openapi-fetch dışı istekler için yetkili fetch. */
export async function authFetch(path: string, init: RequestInit = {}) {
  const run = (token: string | null) => {
    const headers = new Headers(init.headers);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    return fetch(path, { ...init, headers, credentials: "same-origin" });
  };
  let res = await run(accessToken);
  if (res.status === 401) res = await run(await refreshAccessToken());
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(res.status, body.detail);
  }
  return res;
}
