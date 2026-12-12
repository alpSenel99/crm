"use client";

import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ErrorNote, PageHeader, Spinner } from "@/components/ui/page";
import { Command, ConfigList, EnvFileExplain, Explain, HowTo, Step, Steps } from "@/components/setup-steps";
import { api, type Schemas, unwrap } from "@/lib/api";
import { cn, fmtAgo, fmtDateTime } from "@/lib/utils";

type Status = Schemas["WhatsAppStatusOut"];

const GUIDE_URL = "https://github.com/alpSenel99/crm/blob/main/docs/meta-kurulum.md";
const META_URL = "https://developers.facebook.com/apps";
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
        description="Panel, vatandaşlarla WhatsApp'ın resmî işletme altyapısı üzerinden yazışır. Bu altyapıyı WhatsApp'ın sahibi Meta sağlar. Bu sayfa panelin şubenin WhatsApp numarasına bağlanmasını adım adım gösterir; her adım kendiliğinden kontrol edilir."
        actions={
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" disabled={q.isFetching} onClick={() => q.refetch()}>
              <RefreshCw className={cn(q.isFetching && "animate-spin")} /> Yeniden kontrol et
            </Button>
            <Button variant="secondary" size="sm" onClick={() => window.open(GUIDE_URL, "_blank", "noopener")}>
              Ayrıntılı kılavuz
            </Button>
          </div>
        }
      />
      {q.isPending ? <Spinner /> : q.error ? <ErrorNote error={q.error} /> : <Body s={q.data} />}
    </>
  );
}

function Body({ s }: { s: Status }) {
  const live = s.mode === "live";
  const missing = s.config.filter((c) => c.required && !c.set);
  const metaOk = !!s.phone?.ok && !!s.account?.ok;
  const metaError = s.phone?.error || s.account?.error;

  return (
    <div className="max-w-[860px]">
      <Steps>
        <Step
          n={1}
          state={missing.length ? "todo" : "done"}
          title="Meta'dan alınan bilgileri .env dosyasına yazın"
          lead={
            missing.length
              ? `${missing.length} zorunlu bilgi eksik. Bunları Meta'nın geliştirici sitesinden kopyalayıp .env dosyasına yapıştırın.`
              : "Bütün zorunlu bilgiler girilmiş. Değerler güvenlik için burada gösterilmez."
          }
        >
          <ConfigList items={s.config} />
          <Explain>
            <p>
              WhatsApp&apos;ın işletme altyapısını kullanmak için Meta&apos;da bir <b>uygulama</b> açılır. Uygulama, panelin Meta&apos;ya
              kendini tanıttığı hesaptır. Listedeki bilgiler bu uygulamaya aittir: hangi numaradan yazılacağı (numara kimliği), hangi
              işletmeye ait olduğu (işletme hesabı kimliği) ve panelin şifresi (erişim anahtarı).
            </p>
            <p>
              <b>Doğrulama kelimesi</b> (verify token) ise sizin uydurduğunuz, uzun ve tahmin edilmesi zor bir kelimedir; Meta&apos;ya da aynısını
              yazacaksınız (4. adım).
            </p>
          </Explain>
          <Explain title="Adım adım: bilgiler Meta'da nerede?">
            <HowTo
              items={[
                <>
                  <a className="font-semibold text-ink underline" href={META_URL} target="_blank" rel="noopener noreferrer">
                    developers.facebook.com/apps
                  </a>{" "}
                  adresine şubenin Facebook hesabıyla girin ve uygulamayı açın.
                </>,
                <>
                  Sol menüde <b>WhatsApp → API Setup</b>: numara kimliği (Phone number ID) ve işletme hesabı kimliği (WhatsApp Business
                  Account ID) burada yazar.
                </>,
                <>
                  Sol menüde <b>App settings → Basic</b>: uygulama kimliği (App ID) ve uygulama gizli anahtarı (App secret, &quot;Show&quot;
                  düğmesiyle görünür).
                </>,
                <>
                  Kalıcı erişim anahtarı için Meta Business ayarlarında bir <b>sistem kullanıcısı</b> oluşturulur; ayrıntısı kılavuzdadır
                  (sağ üstteki &quot;Ayrıntılı kılavuz&quot;).
                </>,
              ]}
            />
          </Explain>
          <EnvFileExplain />
        </Step>

        <Step
          n={2}
          state={live ? "done" : "todo"}
          title="Deneme modunu kapatın"
          lead={
            live
              ? "Panel gerçek WhatsApp numarasıyla çalışıyor. Bu modda simülatör kapalıdır."
              : "Panel şu an deneme modunda: hiçbir mesaj gerçek telefonlara gitmez, yazışmaları WhatsApp simülatöründe denersiniz. Gerçek numaraya geçmek için .env dosyasında WHATSAPP_MOCK_MODE=false yazın ve sistemi yeniden başlatın:"
          }
        >
          {!live ? (
            <>
              <Command text="WHATSAPP_MOCK_MODE=false" label=".env" />
              <Command text={RESTART_CMD} />
              <p className="mt-2 text-[12.5px] text-ink-3">
                Komutu proje klasöründe açtığınız PowerShell penceresinde çalıştırın; sistem yarım dakika içinde yeni ayarla açılır.
              </p>
            </>
          ) : null}
        </Step>

        <Step
          n={3}
          state={!live ? "todo" : metaOk ? "done" : metaError ? "error" : "todo"}
          title="Meta bilgileri kabul etsin"
          lead={
            !live
              ? "Deneme modu kapanınca panel Meta'ya bağlanır ve numarayı okur. Bilgiler doğruysa burada numaranız görünür."
              : metaOk
                ? "Meta bilgileri kabul etti; numara ve işletme hesabı okunabiliyor."
                : (metaError ?? "Numara kimliği, işletme hesabı kimliği ve erişim anahtarı girilince kontrol edilir.")
          }
        >
          {live && s.phone?.ok ? (
            <dl className="mt-3 grid grid-cols-[max-content_1fr] gap-x-6 gap-y-1.5 rounded-[10px] border border-rule bg-surface px-3 py-2.5 text-[13.5px]">
              <dt className="text-ink-3">Numara</dt>
              <dd className="font-semibold text-ink">{s.phone.display_phone_number}</dd>
              <dt className="text-ink-3">Vatandaşın gördüğü ad</dt>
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
          {live && s.phone?.ok ? (
            <Explain title="Kalite puanı ne demek?">
              <p>
                Meta, numaranızdan giden mesajları vatandaşların ne kadar engellediğine ya da şikâyet ettiğine bakarak puan verir. Puan
                düşerse günlük gönderim sınırı azalır. Rıza vermemiş kişilere mesaj atılmadığı sürece puan yüksek kalır.
              </p>
            </Explain>
          ) : null}
          {live && metaError ? (
            <Explain title="Bu hata ne anlama geliyor?">
              <p>
                Çoğu zaman erişim anahtarı yanlış kopyalanmıştır ya da süresi dolmuştur. Anahtarı Meta&apos;dan yeniden alıp .env dosyasına
                yapıştırın ve sistemi yeniden başlatın. Kimlik numaralarında boşluk ya da fazladan karakter olmadığını da kontrol edin.
              </p>
            </Explain>
          ) : null}
        </Step>

        <Step
          n={4}
          state={s.tunnel.running ? "done" : "todo"}
          title="Gelen mesajlar için bilgisayarı internete açın"
          lead={
            s.tunnel.running
              ? "Bilgisayar internete açık. Aşağıdaki adresi Meta'ya bildirin; Meta vatandaşlardan gelen mesajları bu adrese iletecek."
              : "Vatandaşın yazdığı mesaj önce Meta'ya gider; Meta da onu bize iletmek için internetten ulaşabileceği bir adres ister. Bu bilgisayara geçici bir adres açmak için şu komutu çalıştırın; adres birkaç saniye içinde burada görünür:"
          }
        >
          {s.tunnel.running && s.tunnel.webhook_url ? (
            <>
              <Command text={s.tunnel.webhook_url} label="Adres" />
              <Explain title="Adım adım: adresi Meta'ya bildirme">
                <HowTo
                  items={[
                    <>
                      Meta&apos;da uygulamanızı açın, sol menüde <b>WhatsApp → Configuration</b> bölümüne girin.
                    </>,
                    <>
                      <b>Webhook</b> başlığının yanındaki <b>Edit</b> düğmesine basın.
                    </>,
                    <>
                      <b>Callback URL</b> kutusuna yukarıdaki adresi yapıştırın.
                    </>,
                    <>
                      <b>Verify token</b> kutusuna .env dosyasındaki WHATSAPP_VERIFY_TOKEN değerini yazın ve <b>Verify and save</b> düğmesine
                      basın.
                    </>,
                    <>
                      Aynı sayfadaki <b>Webhook fields</b> listesinde <b>messages</b> satırını bulup <b>Subscribe</b> düğmesine basın.
                    </>,
                  ]}
                />
              </Explain>
              <p className="mt-2 text-[12.5px] text-ink-3">
                Bu adres tünel her yeniden açıldığında değişir; o zaman Meta&apos;daki adresi de güncelleyin. Tünel açıkken panel de internetten
                erişilebilir olur; denemeyi bitirince kapatın: <span className="font-mono">docker compose stop cloudflared</span>
              </p>
            </>
          ) : (
            <>
              <Command text={TUNNEL_CMD} />
              <Explain>
                <p>
                  Bu bilgisayar evde ya da ofiste olduğu için internetten doğrudan ulaşılamaz. <b>Tünel</b>, bilgisayarınızla internet
                  arasında güvenli, geçici bir geçit açar ve ona bir adres verir. Kalıcı bir sunucuya geçince bu adıma gerek kalmaz.
                </p>
              </Explain>
            </>
          )}
        </Step>

        <Step
          n={5}
          state={live && s.webhook.last_received_at ? "done" : "todo"}
          title="Telefonunuzdan bir mesaj atıp deneyin"
          lead={
            !live
              ? s.webhook.last_received_at
                ? `Deneme modunda simülatörden gelen son mesaj ${fmtAgo(s.webhook.last_received_at)}. Gerçek modda burada Meta'dan gelenler görünür.`
                : "Gerçek modda, kendi telefonunuzdan şubenin numarasına WhatsApp'tan yazdığınız mesaj buraya ulaşınca bu adım tamamlanır."
              : s.webhook.last_received_at
                ? `Son mesaj ${fmtAgo(s.webhook.last_received_at)} geldi (${fmtDateTime(s.webhook.last_received_at)}); son 24 saatte ${s.webhook.received_24h} kayıt.`
                : "Henüz Meta'dan mesaj gelmedi. Kendi telefonunuzdan şubenin numarasına WhatsApp'tan bir mesaj yazın. Bir dakika içinde gelmezse 4. adımdaki adresi ve messages aboneliğini kontrol edin."
          }
        />
      </Steps>
      <p className="mt-4 text-[12.5px] text-ink-3">
        Son kontrol {fmtDateTime(s.checked_at)} · sayfa 15 saniyede bir kendiliğinden yenilenir.
      </p>
    </div>
  );
}
