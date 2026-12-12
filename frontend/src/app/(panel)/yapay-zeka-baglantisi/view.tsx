"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PlugZap, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ErrorNote, PageHeader, Spinner } from "@/components/ui/page";
import { Command, ConfigList, EnvFileExplain, Explain, HowTo, Step, type StepState, Steps } from "@/components/setup-steps";
import { api, type Schemas, unwrap } from "@/lib/api";
import { cn, fmtDateTime } from "@/lib/utils";

type Status = Schemas["AiStatusOut"];
type TestResult = Schemas["AiTestOut"];

const CONSOLE_URL = "https://console.anthropic.com";
const ENV_LINES = "AI_PROVIDER=anthropic\nANTHROPIC_API_KEY=buraya-anahtarı-yapıştırın";
const RESTART_CMD = "docker compose up -d --force-recreate backend worker beat";

const usd = (v: number) => `${v.toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} $`;

export function AiStatusPage() {
  const q = useQuery({
    queryKey: ["ai-status"],
    queryFn: () => unwrap(api.GET("/api/v1/system/ai-status")),
    refetchInterval: 30_000,
  });

  return (
    <>
      <PageHeader
        title="Yapay zekâ bağlantısı"
        description="Asistan, vatandaşlardan WhatsApp'tan gelen mesajları okuyup şikâyeti sınıflandırmak ve cevap yazmak için Claude adlı yapay zekâyı kullanır. Bu sayfa onu bağlamayı adım adım gösterir; her adım kendiliğinden kontrol edilir."
        actions={
          <Button variant="secondary" size="sm" disabled={q.isFetching} onClick={() => q.refetch()}>
            <RefreshCw className={cn(q.isFetching && "animate-spin")} /> Yeniden kontrol et
          </Button>
        }
      />
      {q.isPending ? <Spinner /> : q.error ? <ErrorNote error={q.error} /> : <Body s={q.data} />}
    </>
  );
}

function Body({ s }: { s: Status }) {
  const qc = useQueryClient();
  const [test, setTest] = useState<TestResult | null>(null);
  const run = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/system/ai-test")),
    onSuccess: (r) => {
      setTest(r);
      qc.invalidateQueries({ queryKey: ["ai-status"] });
    },
  });
  const real = s.active === "anthropic";
  const testState: StepState = !test ? "todo" : test.ok ? "done" : "error";

  return (
    <div className="max-w-[860px]">
      <Steps>
        <Step
          n={1}
          state={s.key_set ? "done" : "todo"}
          title="Claude hesabı açın ve bir anahtar alın"
          lead={
            s.key_set
              ? "Anahtar alınmış ve sisteme girilmiş. Anahtarın kendisi güvenlik için hiçbir yerde gösterilmez."
              : "Sistemin Claude'u kullanabilmesi için Anthropic'in sitesinde bir hesap açıp oradan bir anahtar almanız gerekir."
          }
        >
          <Explain>
            <p>
              <b>Anahtar</b>, sistemin Claude&apos;a kendini tanıtmak için kullandığı uzun bir şifredir. Elinde bu anahtar olan herkes sizin
              hesabınızdan harcama yapabilir; o yüzden kimseyle paylaşmayın.
            </p>
            <p>
              Bu hesap, kişisel Claude aboneliğinizden (claude.ai) <b>ayrıdır</b>. Aylık sabit ücret yoktur; yapay zekâ kullanıldıkça ödenir.
              Bir vatandaş mesajı yaklaşık 1 sent tutar; ayda 1.000 mesaj yaklaşık 10 dolar eder.
            </p>
            <p>Hesabı şubenin kendisinin açması önerilir; fatura doğrudan şubeye gelir.</p>
          </Explain>
          <Explain title="Adım adım: hesap açma ve anahtar alma">
            <HowTo
              items={[
                <>
                  <a className="font-semibold text-ink underline" href={CONSOLE_URL} target="_blank" rel="noopener noreferrer">
                    console.anthropic.com
                  </a>{" "}
                  adresine gidin ve e-posta adresinizle kaydolun.
                </>,
                <>
                  Sol menüden <b>Billing</b> (ödeme) bölümüne girip bir kart ekleyin ve küçük bir bakiye yükleyin (ör. 10 dolar).
                </>,
                <>
                  Aynı yerde bir <b>harcama sınırı</b> (spend limit) koyun; ör. aylık 50 dolar. Böylece fatura hiçbir zaman bu tutarı aşmaz.
                </>,
                <>
                  Sol menüden <b>API Keys</b> bölümüne girin → <b>Create Key</b> düğmesine basın → anahtara bir ad verin (ör.
                  &quot;Bakırköy CRM&quot;).
                </>,
                <>
                  Ekranda çıkan ve <span className="font-mono">sk-ant-</span> ile başlayan anahtarı kopyalayın. Bu anahtar yalnızca bir kez
                  gösterilir; kaybederseniz yenisini oluşturursunuz.
                </>,
              ]}
            />
          </Explain>
        </Step>

        <Step
          n={2}
          state={real ? "done" : "todo"}
          title="Anahtarı .env dosyasına yazın ve sistemi yeniden başlatın"
          lead={
            real
              ? "Sistem gerçek Claude ile çalışıyor."
              : s.provider === "anthropic" && !s.key_set
                ? "Claude seçilmiş ama anahtar boş; sistem şimdilik sahte yapay zekâyla çalışıyor. Anahtarı .env dosyasına yazıp yeniden başlatın."
                : "Sistem şu an sahte yapay zekâyla çalışıyor: mesajları yalnızca anahtar kelimelere bakarak sınıflandırır, mahalleyi anlayamaz ve hep aynı cevabı yazar. Gerçek Claude'a geçmek için .env dosyasına şu iki satırı yazın:"
          }
        >
          <ConfigList
            items={[
              { key: "AI_PROVIDER", label: "Hangi yapay zekâ kullanılsın (anthropic = Claude)", set: s.provider === "anthropic", required: true },
              { key: "ANTHROPIC_API_KEY", label: "1. adımda aldığınız anahtar", set: s.key_set, required: true },
            ]}
          />
          {!real ? (
            <>
              <Command text={ENV_LINES} label=".env" />
              <p className="mt-3 text-[13.5px] text-ink-2">
                Kaydettikten sonra proje klasöründe PowerShell açıp şu komutu çalıştırın; sistem yeni ayarla yeniden açılır (yarım dakika sürer):
              </p>
              <Command text={RESTART_CMD} />
            </>
          ) : null}
          <EnvFileExplain />
        </Step>

        <Step
          n={3}
          state={testState}
          title="Bağlantıyı deneyin"
          lead={
            test
              ? test.message
              : real
                ? "Düğmeye basınca Claude'a çok kısa bir deneme mesajı gönderilir. Bir kuruştan az tutar ve bu ayın harcamasına eklenir."
                : "Önceki adımlar tamamlanınca buradan gerçek bağlantıyı deneyebilirsiniz."
          }
        >
          <div className="mt-3">
            <Button size="sm" disabled={!real || run.isPending} onClick={() => run.mutate()}>
              <PlugZap /> {run.isPending ? "Deneniyor…" : "Bağlantıyı dene"}
            </Button>
          </div>
          {run.error ? <ErrorNote error={run.error} /> : null}
          {test && !test.ok && real ? (
            <Explain title="Deneme başarısız olursa">
              <ul className="list-disc space-y-1 pl-5">
                <li>
                  <b>HTTP 401:</b> anahtar yanlış ya da silinmiş. Anahtarı yeniden kopyalayıp .env dosyasına yapıştırın.
                </li>
                <li>
                  <b>HTTP 400 veya 403:</b> hesapta bakiye yok ya da kart eklenmemiş. Billing bölümünü kontrol edin.
                </li>
                <li>
                  <b>HTTP 429:</b> hesabın harcama sınırı doldu ya da çok sık istek gitti. Biraz bekleyip yeniden deneyin.
                </li>
                <li>
                  <b>Ulaşılamadı:</b> bu bilgisayarın internet bağlantısını kontrol edin.
                </li>
              </ul>
            </Explain>
          ) : null}
        </Step>
      </Steps>

      <section className="mt-8">
        <h2 className="font-cond text-[19px] font-bold">Durum</h2>
        <dl className="mt-3 divide-y divide-rule-2 border-y border-rule">
          <div className="py-4">
            <dt className="text-[13px] text-ink-3">Bu ayın harcaması</dt>
            <dd className="mt-1">
              <Spend spent={s.month_spend_usd} budget={s.monthly_budget_usd} />
              <p className="mt-2 text-[13px] text-ink-2">
                {real
                  ? "Sınır dolunca asistan cevap yazmayı bırakır, mesajlar görevliye düşer. Sınırı .env dosyasındaki AI_MONTHLY_BUDGET_USD satırıyla değiştirebilirsiniz."
                  : "Sahte yapay zekâ çalışırken bu tutar yalnızca tahmindir; hiçbir ödeme yapılmaz."}
              </p>
            </dd>
          </div>
          <div className="py-4">
            <dt className="text-[13px] text-ink-3">Otomatik cevap</dt>
            <dd className="mt-1 text-[14px] text-ink-2">
              <b className="text-ink">{s.auto_reply ? "Açık." : "Kapalı."}</b>{" "}
              {s.auto_reply
                ? "Asistan emin olduğu basit mesajlara kendisi cevap verir; emin olmadığı ya da hassas bulduğu mesajlar görevlinin onayına düşer."
                : "Asistan cevapları yalnızca taslak olarak hazırlar; her cevabı bir görevli okuyup kendisi gönderir."}{" "}
              {s.real_line && !real ? "Gerçek WhatsApp hattı açıkken sahte yapay zekâ hiçbir zaman kendiliğinden cevap göndermez." : null}
            </dd>
            <Explain title="Hangisini seçmeliyim?">
              <p>
                İlk hafta otomatik cevabı kapalı tutun (.env dosyasında <span className="font-mono">ASSISTANT_AUTO_REPLY=false</span>). Asistanın
                taslaklarını okuyun; cevaplardan memnunsanız açın ve sistemi yeniden başlatın.
              </p>
            </Explain>
          </div>
        </dl>
        <p className="mt-4 text-[12.5px] text-ink-3">
          Kullanılan model: {s.model}. Son kontrol {fmtDateTime(s.checked_at)}.
        </p>
      </section>
    </div>
  );
}

function Spend({ spent, budget }: { spent: number; budget: number }) {
  const pct = budget > 0 ? Math.min(100, (spent / budget) * 100) : 100;
  const tone = pct >= 100 ? "bg-error" : pct >= 80 ? "bg-warn" : "bg-consent";
  return (
    <div>
      <div className="flex items-baseline gap-2">
        <span className="font-cond text-[22px] font-bold text-ink">{usd(spent)}</span>
        <span className="text-[13.5px] text-ink-3">/ aylık sınır {usd(budget)}</span>
      </div>
      <div
        className="mt-2 h-2 max-w-[420px] overflow-hidden rounded-full bg-paper-3"
        role="meter"
        aria-label="Aylık sınırın kullanılan kısmı"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(pct)}
      >
        <div className={cn("h-full rounded-full", tone)} style={{ width: `${Math.max(pct, spent > 0 ? 2 : 0)}%` }} />
      </div>
    </div>
  );
}
