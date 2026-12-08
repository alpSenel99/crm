import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const TZ = "Europe/Istanbul";
const dateFmt = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "short", year: "numeric", timeZone: TZ });
const dateTimeFmt = new Intl.DateTimeFormat("tr-TR", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: TZ,
});
const timeFmt = new Intl.DateTimeFormat("tr-TR", { hour: "2-digit", minute: "2-digit", timeZone: TZ });
const numFmt = new Intl.NumberFormat("tr-TR");

export const fmtDate = (v?: string | null) => (v ? dateFmt.format(new Date(v)) : "–");
export const fmtDateTime = (v?: string | null) => (v ? dateTimeFmt.format(new Date(v)) : "–");
export const fmtTime = (v?: string | null) => (v ? timeFmt.format(new Date(v)) : "");
export const fmtNum = (v?: number | null) => (v == null ? "–" : numFmt.format(v));
export const pct = (part: number, whole: number) =>
  whole ? `%${Math.round((part / whole) * 100).toLocaleString("tr-TR")}` : "–";

/** "2 dk önce", "3 sa önce" gibi göreli zaman */
export function fmtAgo(v?: string | null) {
  if (!v) return "";
  const s = (Date.now() - new Date(v).getTime()) / 1000;
  if (s < 60) return "az önce";
  if (s < 3600) return `${Math.floor(s / 60)} dk önce`;
  if (s < 86400) return `${Math.floor(s / 3600)} sa önce`;
  return fmtDate(v);
}

export function fmtPhone(e164?: string | null) {
  if (!e164) return "–";
  const m = /^\+?90(\d{3})(\d{3})(\d{2})(\d{2})$/.exec(e164);
  return m ? `+90 ${m[1]} ${m[2]} ${m[3]} ${m[4]}` : e164;
}

export const trCompare = (a: string, b: string) => a.localeCompare(b, "tr");
