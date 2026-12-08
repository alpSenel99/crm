"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ConsentMark } from "@/components/ui/badge";
import { ErrorNote, Spinner } from "@/components/ui/page";
import { api, unwrap } from "@/lib/api";
import { useDebounced } from "@/lib/hooks";
import { cn, fmtNum, pct } from "@/lib/utils";
import { cleanFilter, type MemberFilter } from "./filter-form";

/** Filtreye uyan kitle: toplam, rıza veren (gönderilebilir) ve örnek üyeler. */
export function AudiencePreview({ filter }: { filter: MemberFilter }) {
  const f = useDebounced(cleanFilter(filter), 350);
  const q = useQuery({
    queryKey: ["segment-preview", f],
    queryFn: () => unwrap(api.POST("/api/v1/segments/preview", { body: f })),
    placeholderData: keepPreviousData,
  });
  if (q.isPending) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const d = q.data;
  return (
    <div className={cn(q.isPlaceholderData && "opacity-60")}>
      <div className="flex items-baseline gap-6">
        <div>
          <p className="font-cond text-[32px] leading-none font-semibold">{fmtNum(d.total)}</p>
          <p className="mt-1 text-[13px] text-ink-2">üye uyuyor</p>
        </div>
        <div>
          <p className="font-cond text-[32px] leading-none font-semibold text-consent">{fmtNum(d.opted_in)}</p>
          <p className="mt-1 text-[13px] text-ink-2">rıza verdi ({pct(d.opted_in, d.total)})</p>
        </div>
      </div>
      <p className="mt-3 text-[13px] text-ink-3">Kampanyalar yalnızca rıza veren üyelere gönderilir.</p>
      {d.sample.length ? (
        <ul className="mt-4 divide-y divide-rule-2 border-t border-rule-2 text-sm">
          {d.sample.map((m) => (
            <li key={m.id} className="flex items-center justify-between gap-3 py-2">
              <span className="min-w-0">
                <span className="block truncate">{m.full_name}</span>
                <span className="block truncate text-[12.5px] text-ink-3">
                  {[m.district_name, m.province_name].filter(Boolean).join(", ") || "Bölge yok"}
                </span>
              </span>
              <ConsentMark optIn={m.opt_in_status} />
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
