import { cn } from "@/lib/utils";

const tones = {
  neutral: "bg-rule-2 text-ink-2",
  compass: "bg-compass-wash text-compass-ink",
  consent: "bg-consent-wash text-consent",
  warn: "bg-warn-wash text-warn",
  error: "bg-error-wash text-error",
  outline: "border border-rule text-ink-2",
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
        "inline-flex h-[22px] items-center gap-1 rounded-[4px] px-1.5 text-[12px] font-medium whitespace-nowrap",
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
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap text-[13px]", optIn ? "text-consent" : "text-ink-3")}>
      <span className={cn("size-2 rounded-full", optIn ? "bg-consent" : "border border-ink-3")} aria-hidden />
      {optIn ? "Rıza var" : "Rıza yok"}
    </span>
  );
}
