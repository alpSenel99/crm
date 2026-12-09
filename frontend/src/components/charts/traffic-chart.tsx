"use client";

import { useState } from "react";
import { cn, fmtNum } from "@/lib/utils";

export type TrafficDay = { date: string; inbound: number; outbound: number };

// Doğrulanmış iki serili palet (açık zemin, renk körlüğü ayrımı ΔE ≥ 17)
const SERIES = [
  { key: "inbound", label: "Gelen mesaj", color: "#e30a17" },
  { key: "outbound", label: "Giden mesaj", color: "#425b96" },
] as const;

const dayFmt = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "short", timeZone: "UTC" });
const wdFmt = new Intl.DateTimeFormat("tr-TR", { weekday: "long", timeZone: "UTC" });

/** Günlük gelen/giden mesaj — gruplu sütunlar, tek eksen, üzerine gelince değerler. */
export function TrafficChart({ data }: { data: TrafficDay[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);
  const max = Math.max(1, ...data.flatMap((d) => [d.inbound, d.outbound]));
  const step = niceStep(max);
  const top = Math.ceil(max / step) * step;
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step);
  const H = 180;

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] text-ink-2">
        {SERIES.map((s) => (
          <span key={s.key} className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-[2px]" style={{ background: s.color }} aria-hidden />
            {s.label}
          </span>
        ))}
        <button type="button" onClick={() => setAsTable((v) => !v)} className="ml-auto text-compass hover:underline">
          {asTable ? "Grafik olarak göster" : "Tablo olarak göster"}
        </button>
      </div>
      {asTable ? (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-[12.5px] text-ink-2">
              <th className="py-1 font-medium">Gün</th>
              <th className="py-1 text-right font-medium">Gelen</th>
              <th className="py-1 text-right font-medium">Giden</th>
            </tr>
          </thead>
          <tbody>
            {data.map((d) => (
              <tr key={d.date} className="border-t border-rule-2">
                <td className="py-1">{dayFmt.format(new Date(d.date))}</td>
                <td className="py-1 text-right">{fmtNum(d.inbound)}</td>
                <td className="py-1 text-right">{fmtNum(d.outbound)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="relative flex gap-2">
          <div className="relative w-8 shrink-0 text-right text-[11.5px] text-ink-3" style={{ height: H }}>
            {ticks.map((t) => (
              <span key={t} className="absolute right-0 -translate-y-1/2" style={{ top: H - (t / top) * H }}>
                {fmtNum(t)}
              </span>
            ))}
          </div>
          <div className="relative flex-1">
            <div className="pointer-events-none absolute inset-x-0 top-0" style={{ height: H }}>
              {ticks.map((t) => (
                <div
                  key={t}
                  className={cn("absolute inset-x-0 border-t", t === 0 ? "border-ink-3/50" : "border-rule-2")}
                  style={{ top: H - (t / top) * H }}
                />
              ))}
            </div>
            <div className="relative flex" style={{ height: H }} onMouseLeave={() => setHover(null)}>
              {data.map((d, i) => (
                <div
                  key={d.date}
                  className={cn("flex h-full min-w-0 flex-1 items-end justify-center gap-[2px]", hover === i && "bg-rule-2/60")}
                  onMouseEnter={() => setHover(i)}
                >
                  {SERIES.map((s) => (
                    <div
                      key={s.key}
                      className="w-[30%] max-w-[14px] rounded-t-[4px]"
                      style={{ height: `${(d[s.key] / top) * 100}%`, background: s.color, minHeight: d[s.key] ? 2 : 0 }}
                    />
                  ))}
                </div>
              ))}
              {hover != null ? (
                <div
                  className="pointer-events-none absolute -top-2 z-10 w-max -translate-x-1/2 -translate-y-full rounded-[10px] border border-rule bg-surface px-2.5 py-1.5 text-[12.5px] shadow-lg shadow-ink/10"
                  style={{ left: `${((hover + 0.5) / data.length) * 100}%` }}
                >
                  <p className="font-medium">
                    {dayFmt.format(new Date(data[hover].date))}, {wdFmt.format(new Date(data[hover].date))}
                  </p>
                  {SERIES.map((s) => (
                    <p key={s.key} className="flex items-center gap-1.5 text-ink-2">
                      <span className="size-2 rounded-[2px]" style={{ background: s.color }} aria-hidden />
                      {s.label}: <span className="text-ink">{fmtNum(data[hover][s.key])}</span>
                    </p>
                  ))}
                </div>
              ) : null}
            </div>
            <div className="mt-1.5 flex text-[11.5px] text-ink-3">
              {data.map((d, i) => (
                <span key={d.date} className="flex-1 text-center">
                  {i % 2 === data.length % 2 ? dayFmt.format(new Date(d.date)) : ""}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function niceStep(max: number) {
  const raw = max / 4;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const n = raw / mag;
  return Math.max(1, (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * mag);
}
