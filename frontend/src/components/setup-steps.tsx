"use client";

/** Bağlantı sayfalarının (WhatsApp, yapay zekâ) ortak adım parçaları. */

import { Check, ChevronRight, CircleDashed, Copy, X } from "lucide-react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";

export type StepState = "done" | "todo" | "error";

export function Steps({ children }: { children: React.ReactNode }) {
  return <ol className="border-t border-ink">{children}</ol>;
}

export function Step({
  n,
  state,
  title,
  lead,
  children,
}: {
  n: number;
  state: StepState;
  title: string;
  lead: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <li className="grid grid-cols-[36px_1fr] gap-x-3 border-b border-rule py-5">
      <Mark state={state} n={n} />
      <div className="min-w-0">
        <h2 className="font-cond text-[17px] leading-tight font-bold">{title}</h2>
        <p className={cn("mt-1 text-[14px] leading-relaxed", state === "error" ? "text-error" : "text-ink-2")}>{lead}</p>
        {children}
      </div>
    </li>
  );
}

/** "Bu ne demek?" açılır açıklaması: teknik bilgisi olmayan biri için sade anlatım. */
export function Explain({ title = "Bu ne demek?", children }: { title?: string; children: React.ReactNode }) {
  return (
    <details className="group mt-3 rounded-[10px] border border-rule bg-paper-2">
      <summary className="flex cursor-pointer list-none items-center gap-1.5 px-3 py-2 text-[13px] font-semibold text-ink-2 hover:text-ink [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-3.5 transition-transform group-open:rotate-90" />
        {title}
      </summary>
      <div className="space-y-2 border-t border-rule px-3 py-3 text-[13.5px] leading-relaxed text-ink-2">{children}</div>
    </details>
  );
}

/** Numaralı, sırayla yapılacak alt adımlar (ör. bir sitede tıklanacak yerler). */
export function HowTo({ items }: { items: React.ReactNode[] }) {
  return (
    <ol className="list-decimal space-y-1 pl-5 marker:font-semibold marker:text-ink-3">
      {items.map((it, i) => (
        <li key={i}>{it}</li>
      ))}
    </ol>
  );
}

export function ConfigList({ items }: { items: { key: string; label: string; set: boolean; required: boolean }[] }) {
  return (
    <ul className="mt-3 divide-y divide-rule-2 rounded-[10px] border border-rule bg-surface">
      {items.map((c) => (
        <li key={c.key} className="flex items-center gap-3 px-3 py-2 text-[13.5px]">
          <Mark state={c.set ? "done" : "todo"} small />
          <span className="min-w-0 flex-1">
            <span className="font-mono text-[12.5px] text-ink">{c.key}</span>
            <span className="block text-[12.5px] text-ink-3">{c.label}</span>
          </span>
          <span className={cn("shrink-0 text-[12.5px]", c.set ? "text-consent" : "text-ink-3")}>
            {c.set ? "Girildi" : c.required ? "Eksik" : "İsteğe bağlı"}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function Mark({ state, n, small }: { state: StepState; n?: number; small?: boolean }) {
  const size = small ? "size-5" : "size-8";
  const label = state === "done" ? "Tamam" : state === "error" ? "Sorun var" : "Bekliyor";
  if (state === "done")
    return (
      <span className={cn("grid shrink-0 place-items-center rounded-full bg-consent text-white", size)} role="img" aria-label={label}>
        <Check className={small ? "size-3" : "size-4"} strokeWidth={3} />
      </span>
    );
  if (state === "error")
    return (
      <span className={cn("grid shrink-0 place-items-center rounded-full bg-error text-white", size)} role="img" aria-label={label}>
        <X className={small ? "size-3" : "size-4"} strokeWidth={3} />
      </span>
    );
  return (
    <span
      className={cn("grid shrink-0 place-items-center rounded-full border border-ink-3 text-ink-2", size, small ? "" : "font-cond text-[15px] font-bold")}
      role="img"
      aria-label={label}
    >
      {small ? <CircleDashed className="size-3 text-ink-3" /> : n}
    </span>
  );
}

export function Command({ text, label }: { text: string; label?: string }) {
  return (
    <div className="mt-3 flex items-stretch overflow-hidden rounded-[10px] border border-rule bg-surface">
      {label ? <span className="shrink-0 border-r border-rule bg-paper-2 px-3 py-2 text-[12.5px] text-ink-3">{label}</span> : null}
      <code className="min-w-0 flex-1 overflow-x-auto px-3 py-2 font-mono text-[12.5px] whitespace-pre text-ink">{text}</code>
      <button
        type="button"
        className="flex shrink-0 items-center gap-1.5 border-l border-rule px-3 text-[12.5px] font-semibold text-ink-2 hover:bg-paper-3 hover:text-ink"
        onClick={() => navigator.clipboard.writeText(text).then(() => toast.success("Kopyalandı"))}
      >
        <Copy className="size-3.5" /> Kopyala
      </button>
    </div>
  );
}

/** .env dosyasının ne olduğunu ve nasıl açılacağını anlatan ortak açıklama. */
export function EnvFileExplain() {
  return (
    <Explain title=".env dosyası nedir, nasıl açılır?">
      <p>
        .env, sistemin gizli ayarlarını tutan düz bir metin dosyasıdır. Şifre ve anahtarlar panele değil bu dosyaya yazılır; böylece
        ekrana, kayıtlara ya da GitHub&apos;a hiçbir zaman çıkmazlar.
      </p>
      <HowTo
        items={[
          <>Proje klasörünü açın (ör. Masaüstü → crm).</>,
          <>
            <b>.env</b> adlı dosyaya sağ tıklayın → <b>Birlikte aç</b> → <b>Not Defteri</b>.
          </>,
          <>
            İlgili satırı bulun; yoksa en alta ekleyin. Eşittir işaretinin iki yanında boşluk bırakmayın, tırnak koymayın.
          </>,
          <>Kaydedin (Ctrl+S) ve dosyayı kapatın.</>,
        ]}
      />
      <p>Bu dosyayı kimseyle paylaşmayın, sohbetlere ya da e-postaya yapıştırmayın.</p>
    </Explain>
  );
}
