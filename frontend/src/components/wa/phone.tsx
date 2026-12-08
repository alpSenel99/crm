import { ChevronLeft, MoreVertical, Phone, Video } from "lucide-react";
import { cn } from "@/lib/utils";

/** WhatsApp sohbet ekranını andıran telefon çerçevesi (önizleme ve simülatör). */
export function PhoneFrame({
  title,
  subtitle,
  children,
  footer,
  className,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "mx-auto flex w-full max-w-[360px] flex-col overflow-hidden rounded-[34px] border-[10px] border-[#1d2427] bg-[#1d2427] shadow-xl shadow-ink/20",
        className,
      )}
    >
      <div className="flex items-center gap-2 rounded-t-[24px] bg-[#008069] px-3 py-2.5 text-white">
        <ChevronLeft className="size-5 shrink-0" aria-hidden />
        <span className="grid size-8 shrink-0 place-items-center rounded-full bg-white/25 text-[13px] font-semibold">
          {title.slice(0, 1).toLocaleUpperCase("tr")}
        </span>
        <span className="min-w-0 flex-1 leading-tight">
          <span className="block truncate text-[15px] font-medium">{title}</span>
          {subtitle ? <span className="block truncate text-[12px] text-white/75">{subtitle}</span> : null}
        </span>
        <Video className="size-4.5 opacity-90" aria-hidden />
        <Phone className="size-4 opacity-90" aria-hidden />
        <MoreVertical className="size-4.5 opacity-90" aria-hidden />
      </div>
      <div
        className="relative min-h-0 flex-1 overflow-y-auto bg-wa-chat px-2.5 py-3"
        style={{
          backgroundImage:
            "radial-gradient(rgba(0,0,0,0.035) 1px, transparent 1px), radial-gradient(rgba(0,0,0,0.03) 1px, transparent 1px)",
          backgroundSize: "18px 18px, 18px 18px",
          backgroundPosition: "0 0, 9px 9px",
        }}
      >
        {children}
      </div>
      {footer ? <div className="rounded-b-[24px] bg-[#f0f2f5] px-2 py-2">{footer}</div> : <div className="h-3 rounded-b-[24px] bg-wa-chat" />}
    </div>
  );
}
