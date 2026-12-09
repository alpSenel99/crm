"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, CircleDashed, Copy, RefreshCw, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ErrorNote, PageHeader, Spinner } from "@/components/ui/page";
import { api, type Schemas, unwrap } from "@/lib/api";
import { cn, fmtAgo, fmtDateTime } from "@/lib/utils";

type Status = Schemas["WhatsAppStatusOut"];
type State = "done" | "todo" | "error";

const GUIDE_URL = "https://github.com/alpSenel99/crm/blob/main/docs/meta-kurulum.md";
const TUNNEL_CMD = "docker compose --profile tunnel up -d cloudflared";
const RESTART_CMD = "docker compose up -d --force-recreate backend worker beat";

const QUALITY: Record<string, string> = { GREEN: "Yüksek", YELLOW: "Orta", RED: "Düşük", UNKNOWN: "Henüz yok" };

export function WhatsAppStatusPage() {
  const q = useQuery({
    queryKey: ["whatsapp-status"],
    queryFn: () => unwrap(api.GET("/api/v1/system/whatsapp-status")),
    refetchInterval: 15_000,
  });

  return (
    <>
      <PageHeader
        title="WhatsApp bağlantısı"
        description="Panelin gerçek Meta WhatsApp hesabına bağlanması için gereken adımlar. Her adım kendiliğinden kontrol edilir."
        actions={
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" disabled={q.isFetching} onClick={() => q.refetch()}>
              <RefreshCw className={cn(q.isFetching && "animate-spin")} /> Yeniden kontrol et
            </Button>
            <Button variant="secondary" size="sm" onClick={() => window.open(GUIDE_URL, "_blank", "noopener")}>
              Kurulum kılavuzu
            </Button>
          </div>
        }
      />
      {q.isPending ? <Spinner /> : q.error ? <ErrorNote error={q.error} /> : <Steps s={q.data} />}
    </>
  );
}

function Steps({ s }: { s: Status }) {
  const live = s.mode === "live";
  const missing = s.config.filter((c) => c.required && !c.set);
  const metaOk = !!s.phone?.ok && !!s.account?.ok;
  const metaError = s.phone?.error || s.account?.error;

  return (
    <div className="max-w-[860px]">
      <ol className="border-t border-ink">
        <Step
          n={1}
          state={missing.length ? "todo" : "done"}
          title="Meta bilgilerini .env dosyasına yaz"
          lead={
            missing.length
              ? `${missing.length} zorunlu bilgi eksik. Değerleri Meta'nın WhatsApp → API Setup ve App settings → Basic sayfalarından alıp proje klasöründeki .env dosyasına yapıştırın.`
              : "Bütün zorunlu bilgiler girilmiş. Değerler güvenlik için burada gösterilmez."
          }
        >
          <ul className="mt-3 divide-y divide-rule-2 rounded-[10px] border border-rule bg-surface">
            {s.config.map((c) => (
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
        </Step>

        <Step
          n={2}
          state={live ? "done" : "todo"}
          title="Test modunu kapat"
          lead={
            live
              ? "Panel gerçek Meta hesabıyla çalışıyor. Simülatör bu modda kapalıdır."
              : "Panel şu an test modunda: mesajlar gerçek telefonlara gitmez, simülatör çalışır. .env dosyasında WHATSAPP_MOCK_MODE=false yapıp arka ucu yeniden başlatın:"
          }
        >
          {!live ? <Command text={RESTART_CMD} /> : null}
        </Step>

        <Step
          n={3}
          state={!live ? "todo" : metaOk ? "done" : metaError ? "error" : "todo"}
          title="Meta anahtarı kabul etsin"
          lead={
            !live
              ? "Test modu kapanınca Meta'ya bağlanılıp numara ve işletme hesabı okunur."
              : metaOk
                ? "Meta anahtarı kabul etti; numara ve işletme hesabı okunabiliyor."
                : (metaError ?? "Numara kimliği, işletme hesabı kimliği ve erişim anahtarı girilince kontrol edilir.")
          }
        >
          {live && s.phone?.ok ? (
            <dl className="mt-3 grid grid-cols-[max-content_1fr] gap-x-6 gap-y-1.5 rounded-[10px] border border-rule bg-surface px-3 py-2.5 text-[13.5px]">
              <dt className="text-ink-3">Numara</dt>
              <dd className="font-semibold text-ink">{s.phone.display_phone_number}</dd>
              <dt className="text-ink-3">Görünen ad</dt>
              <dd>{s.phone.verified_name ?? "—"}</dd>
              <dt className="text-ink-3">Kalite puanı</dt>
              <dd>{QUALITY[s.phone.quality_rating ?? "UNKNOWN"] ?? s.phone.quality_rating}</dd>
              {s.account?.ok ? (
                <>
                  <dt className="text-ink-3">İşletme hesabı</dt>
                  <dd>{s.account.name}</dd>
                </>
              ) : null}
            </dl>
          ) : null}
        </Step>

        <Step
          n={4}
          state={s.tunnel.running ? "done" : "todo"}
          title="Bilgisayarı internete aç (tünel)"
          lead={
            s.tunnel.running
              ? "Tünel açık. Aşağıdaki adresi Meta'da WhatsApp → Configuration → Webhook → Edit ekranına yapıştırın; Verify token kutusuna .env'deki WHATSAPP_VERIFY_TOKEN değerini yazın. Sonra Webhook fields listesinde messages alanına abone olun."
              : "Meta'nın üyelerden gelen mesajları bu bilgisayara iletebilmesi için geçici bir https adresi gerekir. Şu komutla açın; adres birkaç saniye içinde burada görünür:"
          }
        >
          {s.tunnel.running && s.tunnel.webhook_url ? (
            <Command text={s.tunnel.webhook_url} label="Callback URL" />
          ) : (
            <Command text={TUNNEL_CMD} />
          )}
          {s.tunnel.running ? (
            <p className="mt-2 text-[12.5px] text-ink-3">
              Adres tünel her yeniden açıldığında değişir; o zaman Meta&apos;daki Callback URL&apos;yi de güncelleyin. Tünel açıkken panel de
              internetten erişilebilir olur, testi bitirince kapatın: <span className="font-mono">docker compose stop cloudflared</span>
            </p>
          ) : null}
        </Step>

        <Step
          n={5}
          state={live && s.webhook.last_received_at ? "done" : "todo"}
          title="Meta'dan mesaj gelsin"
          lead={
            !live
              ? s.webhook.last_received_at
                ? `Test modunda simülatörden gelen son olay ${fmtAgo(s.webhook.last_received_at)}. Gerçek modda burada Meta'dan gelenler görünür.`
                : "Gerçek modda, telefonunuzdan test numarasına yazdığınız mesaj buraya ulaşınca bu adım tamamlanır."
              : s.webhook.last_received_at
                ? `Son olay ${fmtAgo(s.webhook.last_received_at)} geldi (${fmtDateTime(s.webhook.last_received_at)}); son 24 saatte ${s.webhook.received_24h} olay.`
                : "Henüz Meta'dan olay gelmedi. Telefonunuzdan test numarasına WhatsApp'tan bir mesaj yazın; gelmezse webhook adresini ve messages aboneliğini kontrol edin."
          }
        />
      </ol>
      <p className="mt-4 text-[12.5px] text-ink-3">
        Son kontrol {fmtDateTime(s.checked_at)} · Graph API {s.api_version} · sayfa 15 saniyede bir kendiliğinden yenilenir.
      </p>
    </div>
  );
}

function Step({
  n,
  state,
  title,
  lead,
  children,
}: {
  n: number;
  state: State;
  title: string;
  lead: string;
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

function Mark({ state, n, small }: { state: State; n?: number; small?: boolean }) {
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

function Command({ text, label }: { text: string; label?: string }) {
  return (
    <div className="mt-3 flex items-stretch overflow-hidden rounded-[10px] border border-rule bg-surface">
      {label ? <span className="shrink-0 border-r border-rule bg-paper-2 px-3 py-2 text-[12.5px] text-ink-3">{label}</span> : null}
      <code className="min-w-0 flex-1 overflow-x-auto px-3 py-2 font-mono text-[12.5px] whitespace-nowrap text-ink">{text}</code>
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
