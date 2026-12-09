"use client";

import { ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { cn, fmtNum } from "@/lib/utils";
import { Button } from "./button";

export function PageHeader({
  title,
  description,
  actions,
  back,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  back?: React.ReactNode;
}) {
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        {back}
        <h1 className="font-cond text-[30px] leading-[1.05] font-bold tracking-[-0.035em]">{title}</h1>
        {description ? <p className="mt-2 max-w-[68ch] text-[14.5px] leading-relaxed text-ink-2">{description}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}

export function Spinner({ className, label = "Yükleniyor" }: { className?: string; label?: string }) {
  return (
    <span role="status" className={cn("inline-flex items-center gap-2 text-sm text-ink-3", className)}>
      <Loader2 className="size-4 animate-spin" aria-hidden />
      {label}
    </span>
  );
}

export function Empty({
  title,
  children,
  action,
  className,
}: {
  title: React.ReactNode;
  children?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("rounded-[12px] border border-dashed border-rule bg-paper-2 px-6 py-10 text-center", className)}>
      <p className="font-semibold text-ink">{title}</p>
      {children ? <p className="mx-auto mt-1 max-w-[52ch] text-sm text-ink-2">{children}</p> : null}
      {action ? <div className="mt-4 flex justify-center">{action}</div> : null}
    </div>
  );
}

export function ErrorNote({ error, className }: { error: unknown; className?: string }) {
  const message = error instanceof Error ? error.message : "Veriler alınamadı.";
  return (
    <div role="alert" className={cn("rounded-[10px] border border-error/30 bg-error-wash px-3 py-2 text-sm text-error", className)}>
      {message}
    </div>
  );
}

export function Pager({
  page,
  size,
  total,
  onPage,
}: {
  page: number;
  size: number;
  total: number;
  onPage: (p: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(total / size));
  const from = total === 0 ? 0 : (page - 1) * size + 1;
  const to = Math.min(total, page * size);
  return (
    <div className="mt-3 flex items-center justify-between text-[13px] text-ink-2">
      <span>
        {fmtNum(from)}–{fmtNum(to)} / {fmtNum(total)} kayıt
      </span>
      <div className="flex items-center gap-1">
        <Button size="icon" variant="ghost" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Önceki sayfa">
          <ChevronLeft />
        </Button>
        <span className="px-1">
          {page} / {pages}
        </span>
        <Button
          size="icon"
          variant="ghost"
          disabled={page >= pages}
          onClick={() => onPage(page + 1)}
          aria-label="Sonraki sayfa"
        >
          <ChevronRight />
        </Button>
      </div>
    </div>
  );
}

export function Section({
  title,
  actions,
  className,
  children,
}: {
  title?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <section className={cn("rounded-[12px] border border-rule bg-paper-2", className)}>
      {title ? (
        <div className="flex items-center justify-between gap-3 border-b border-rule px-4 py-3">
          <h2 className="font-cond text-[17px] font-bold">{title}</h2>
          {actions}
        </div>
      ) : null}
      <div className="p-4">{children}</div>
    </section>
  );
}
