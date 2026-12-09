import { cn } from "@/lib/utils";

/*
 * Durum hapları: kırmızı-açık "etkin / sürüyor", yeşil "tamam / rıza var", çerçeve "dikkat",
 * dolu bordo "hata". Renk tek başına anlam taşımaz; metin her zaman durumu ayrıca söyler.
 */
const tones = {
  neutral: "bg-paper-3 text-ink-2",
  compass: "bg-compass-wash text-compass-ink",
  consent: "bg-consent-wash text-consent",
  warn: "bg-surface text-ink shadow-[inset_0_0_0_1px_var(--ink)]",
  error: "bg-error text-white",
  outline: "bg-transparent text-ink-3 shadow-[inset_0_0_0_1px_var(--rule)]",
  on: "bg-ink text-paper",
} as const;

export type Tone = keyof typeof tones;

export function Badge({
  tone = "neutral",
  className,
  ...props
}: React.ComponentProps<"span"> & { tone?: Tone }) {
  return (
    <span
      className={cn(
        "inline-flex h-[22px] items-center gap-1 rounded-full px-2 text-[12px] font-semibold whitespace-nowrap",
        tones[tone],
        className,
      )}
      {...props}
    />
  );
}

/** Rıza durumu tek bakışta okunmalı: nokta + metin, yalnızca renge güvenmez. */
export function ConsentMark({ optIn }: { optIn: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap text-[13px]", optIn ? "font-semibold text-consent" : "text-ink-3")}>
      <span className={cn("size-2 rounded-full", optIn ? "bg-consent" : "border border-ink-3")} aria-hidden />
      {optIn ? "Rıza var" : "Rıza yok"}
    </span>
  );
}
