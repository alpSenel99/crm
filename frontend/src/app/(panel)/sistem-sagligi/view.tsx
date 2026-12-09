"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, Minus, RefreshCw, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ErrorNote, PageHeader, Spinner } from "@/components/ui/page";
import { api, type Schemas, unwrap } from "@/lib/api";
import { cn, fmtAgo } from "@/lib/utils";

type Health = Schemas["HealthOut"];
type Item = Health["checks"][number];

const STATE_LABEL: Record<Item["state"], string> = { ok: "Sorun yok", warn: "Dikkat", error: "Sorun var" };

export function SystemHealthPage() {
  const q = useQuery({
    queryKey: ["system-health"],
    queryFn: () => unwrap(api.GET("/api/v1/system/health")),
    refetchInterval: 30_000,
  });
  return (
    <>
      <PageHeader
        title="Sistem sağlığı"
        description="Gönderim kuyruğu, WhatsApp hataları ve yedekler 5 dakikada bir kontrol edilir. Bir sorun çıkınca merkez yöneticilerine bildirim gider."
        actions={
          <Button variant="secondary" size="sm" disabled={q.isFetching} onClick={() => q.refetch()}>
            <RefreshCw className={cn(q.isFetching && "animate-spin")} /> Yeniden kontrol et
          </Button>
        }
      />
      {q.isPending ? <Spinner /> : q.error ? <ErrorNote error={q.error} /> : <Checks h={q.data} />}
    </>
  );
}

function Checks({ h }: { h: Health }) {
  const bad = h.checks.filter((c) => c.state === "error").length;
  return (
    <div className="max-w-[860px]">
      <p className={cn("mb-4 text-[15px] font-semibold", bad ? "text-error" : "text-consent")}>
        {bad ? `${bad} konuda sorun var.` : "Her şey yolunda."}
        <span className="ml-2 text-[13px] font-normal text-ink-3">Son kontrol {fmtAgo(h.checked_at)}</span>
      </p>
      <ul className="divide-y divide-rule-2 border-y border-ink">
        {h.checks.map((c) => (
          <li key={c.key} className="flex items-start gap-3 py-3.5">
            <StateMark state={c.state} />
            <div className="min-w-0 flex-1">
              <p className="text-[15px] font-semibold text-ink">{c.label}</p>
              <p className="mt-0.5 text-[13.5px] text-ink-2">{c.detail}</p>
            </div>
            <span
              className={cn(
                "shrink-0 text-[12.5px]",
                c.state === "ok" ? "text-consent" : c.state === "error" ? "text-error" : "text-ink-2",
              )}
            >
              {STATE_LABEL[c.state]}
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-4 text-[13px] text-ink-3">
        Hata izleme {h.monitoring ? "açık: beklenmeyen hatalar izleme sunucusuna gönderiliyor (kişisel veri olmadan)." : "kapalı. Açmak için .env.production dosyasına SENTRY_DSN girin."}
      </p>
    </div>
  );
}

function StateMark({ state }: { state: Item["state"] }) {
  const cls = "grid size-6 shrink-0 place-items-center rounded-full";
  if (state === "ok")
    return (
      <span className={cn(cls, "bg-consent text-white")} aria-hidden>
        <Check className="size-3.5" strokeWidth={3} />
      </span>
    );
  if (state === "error")
    return (
      <span className={cn(cls, "bg-error text-white")} aria-hidden>
        <X className="size-3.5" strokeWidth={3} />
      </span>
    );
  return (
    <span className={cn(cls, "border border-ink-2 text-ink-2")} aria-hidden>
      <Minus className="size-3.5" strokeWidth={3} />
    </span>
  );
}
