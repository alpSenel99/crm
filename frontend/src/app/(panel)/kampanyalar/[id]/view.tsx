"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, CircleX, Pause, Pencil, Play, Rocket, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { BackLink } from "@/components/ui/back-link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Select } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Pager, Section, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { TemplateCard } from "@/components/wa/bubble";
import { PhoneFrame } from "@/components/wa/phone";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { CAMPAIGN_STATUS, RECIPIENT_STATUS } from "@/lib/labels";
import { cn, fmtDateTime, fmtNum, pct } from "@/lib/utils";

type Stats = {
  total: number;
  sent: number;
  delivered: number;
  read: number;
  failed: number;
  skipped_no_consent: number;
  skipped_invalid: number;
  pending: number;
  replied: number;
  button_clicks: Record<string, number>;
};

export function CampaignDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useAuth();
  const router = useRouter();
  const qc = useQueryClient();
  const [confirmLaunch, setConfirmLaunch] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const path = { params: { path: { campaign_id: id } } };

  const c = useQuery({
    queryKey: ["campaign", id],
    queryFn: () => unwrap(api.GET("/api/v1/campaigns/{campaign_id}", path)),
    refetchInterval: (q) => (q.state.data?.status === "RUNNING" || q.state.data?.status === "SCHEDULED" ? 4000 : false),
  });
  const status = c.data?.status;
  const isDraft = status === "DRAFT";
  const template = useQuery({
    queryKey: ["template", c.data?.template_id],
    queryFn: () =>
      unwrap(api.GET("/api/v1/templates/{template_id}", { params: { path: { template_id: c.data!.template_id } } })),
    enabled: !!c.data,
  });
  const audience = useQuery({
    queryKey: ["campaign", id, "audience"],
    queryFn: () => unwrap(api.GET("/api/v1/campaigns/{campaign_id}/audience", path)),
    enabled: isDraft,
  });
  const stats = useQuery({
    queryKey: ["campaign", id, "stats", status],
    queryFn: async () => (await unwrap(api.GET("/api/v1/campaigns/{campaign_id}/stats", path))) as unknown as Stats,
    enabled: !!status && !isDraft,
    refetchInterval: status === "RUNNING" ? 4000 : false,
  });

  const useAct = (action: "launch" | "pause" | "resume" | "cancel", done: string) =>
    useMutation({
      mutationFn: () => unwrap(api.POST(`/api/v1/campaigns/{campaign_id}/${action}`, path)),
      onSuccess: (res) => {
        qc.setQueryData(["campaign", id], res);
        qc.invalidateQueries({ queryKey: ["campaigns"] });
        qc.invalidateQueries({ queryKey: ["campaign", id] });
        toast.success(done);
        setConfirmLaunch(false);
        setConfirmCancel(false);
      },
    });
  const launch = useAct("launch", c.data?.scheduled_at ? "Kampanya zamanlandı" : "Kampanya başlatıldı");
  const pause = useAct("pause", "Kampanya duraklatıldı");
  const resume = useAct("resume", "Kampanya devam ediyor");
  const cancel = useAct("cancel", "Kampanya iptal edildi");
  const del = useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/campaigns/{campaign_id}", path)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["campaigns"] });
      toast.success("Taslak silindi");
      router.push("/kampanyalar");
    },
  });

  if (c.isPending) return <Spinner />;
  if (c.error) return <ErrorNote error={c.error} />;
  const camp = c.data;
  const st = CAMPAIGN_STATUS[camp.status];
  const canSend = can("campaign:send");
  const errors = audience.data?.errors ?? [];
  const actionError = launch.error ?? pause.error ?? resume.error ?? cancel.error ?? del.error;

  return (
    <>
      <PageHeader
        back={<BackLink href="/kampanyalar">Kampanyalar</BackLink>}
        title={camp.name}
        description={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <Badge tone={st?.tone}>{st?.label ?? camp.status}</Badge>
            {template.data ? (
              <Link href={`/sablonlar/${template.data.id}`} className="hover:text-compass">
                Şablon: {template.data.name}
              </Link>
            ) : null}
            {camp.scheduled_at ? <span>Zaman: {fmtDateTime(camp.scheduled_at)}</span> : null}
            <span>Saniyede en fazla {camp.rate_limit_per_sec} mesaj</span>
          </span>
        }
        actions={
          canSend ? (
            <>
              {isDraft ? (
                <>
                  <Button size="sm" variant="ghost" onClick={() => del.mutate()} disabled={del.isPending}>
                    <Trash2 /> Sil
                  </Button>
                  <Button size="sm" asChild>
                    <Link href={`/kampanyalar/${id}/duzenle`}>
                      <Pencil /> Düzenle
                    </Link>
                  </Button>
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={!audience.data || errors.length > 0 || audience.data.eligible === 0}
                    onClick={() => setConfirmLaunch(true)}
                  >
                    <Rocket /> {camp.scheduled_at ? "Zamanla" : "Gönderimi başlat"}
                  </Button>
                </>
              ) : null}
              {camp.status === "RUNNING" ? (
                <Button size="sm" onClick={() => pause.mutate()} disabled={pause.isPending}>
                  <Pause /> Duraklat
                </Button>
              ) : null}
              {camp.status === "PAUSED" ? (
                <Button size="sm" variant="primary" onClick={() => resume.mutate()} disabled={resume.isPending}>
                  <Play /> Devam ettir
                </Button>
              ) : null}
              {["RUNNING", "PAUSED", "SCHEDULED"].includes(camp.status) ? (
                <Button size="sm" variant="danger-outline" onClick={() => setConfirmCancel(true)}>
                  İptal et
                </Button>
              ) : null}
            </>
          ) : null
        }
      />
      {actionError ? <ErrorNote error={actionError} className="mb-4" /> : null}
      {camp.error ? <ErrorNote error={new Error(camp.error)} className="mb-4" /> : null}

      {isDraft ? (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
          <Section title="Gönderime hazırlık">
            {audience.isPending ? (
              <Spinner />
            ) : audience.error ? (
              <ErrorNote error={audience.error} />
            ) : (
              <>
                <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                  <Num label="Hedef kitle" value={audience.data.total} />
                  <Num label="Gönderilecek" value={audience.data.eligible} tone="consent" />
                  <Num label="Rıza yok, atlanacak" value={audience.data.no_consent} />
                  <Num label="Telefonu geçersiz" value={audience.data.invalid} />
                </dl>
                <ul className="mt-5 space-y-2 border-t border-rule-2 pt-4 text-sm">
                  {errors.length ? (
                    errors.map((e) => (
                      <li key={e} className="flex gap-2 text-error">
                        <CircleX className="mt-0.5 size-4 shrink-0" /> {e}
                      </li>
                    ))
                  ) : (
                    <li className="flex gap-2 text-consent">
                      <CircleCheck className="mt-0.5 size-4 shrink-0" /> Şablon onaylı, değişkenler ve medya tamam.
                    </li>
                  )}
                </ul>
              </>
            )}
          </Section>
          <aside>
            <PhoneFrame
              title="Teşkilat"
              subtitle={audience.data?.preview ? `${String(audience.data.preview.member_name)} için örnek` : "Önizleme"}
              className="h-[480px]"
            >
              {audience.data?.preview ? (
                <div className="max-w-[88%] rounded-[8px] rounded-tl-[2px] bg-white px-2 py-1.5 text-[14px] leading-snug text-[#111b21] shadow-[0_1px_0.5px_rgba(11,20,26,0.13)]">
                  <TemplateCard p={{ ...(audience.data.preview as object), buttons: undefined }} />
                  {((audience.data.preview.buttons as string[] | undefined) ?? []).map((b) => (
                    <p key={b} className="-mx-2 mt-1 border-t border-black/8 pt-1.5 text-center text-[13.5px] text-[#027eb5]">
                      {b}
                    </p>
                  ))}
                </div>
              ) : (
                <p className="mt-20 text-center text-[13px] text-[#667781]">Rıza veren bir üye bulununca örnek mesaj burada görünür.</p>
              )}
            </PhoneFrame>
          </aside>
        </div>
      ) : stats.data ? (
        <StatsView id={id} stats={stats.data} campaignStatus={camp.status} />
      ) : (
        <Spinner />
      )}

      <Dialog open={confirmLaunch} onOpenChange={setConfirmLaunch}>
        <DialogContent
          title={camp.scheduled_at ? "Kampanyayı zamanla" : "Gönderimi başlat"}
          description={
            camp.scheduled_at
              ? `${fmtDateTime(camp.scheduled_at)} tarihinde ${fmtNum(audience.data?.eligible)} üyeye gönderilecek.`
              : `${fmtNum(audience.data?.eligible)} üyeye WhatsApp mesajı gönderilecek. Başladıktan sonra duraklatabilir veya iptal edebilirsiniz; gönderilen mesajlar geri alınamaz.`
          }
        >
          <DialogFooter className="mt-0">
            <Button variant="ghost" onClick={() => setConfirmLaunch(false)}>
              Vazgeç
            </Button>
            <Button variant="primary" onClick={() => launch.mutate()} disabled={launch.isPending}>
              {camp.scheduled_at ? "Zamanla" : `${fmtNum(audience.data?.eligible)} üyeye gönder`}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <Dialog open={confirmCancel} onOpenChange={setConfirmCancel}>
        <DialogContent title="Kampanyayı iptal et" description="Sırada bekleyen mesajlar gönderilmez. Bu işlem geri alınamaz.">
          <DialogFooter className="mt-0">
            <Button variant="ghost" onClick={() => setConfirmCancel(false)}>
              Vazgeç
            </Button>
            <Button variant="danger" onClick={() => cancel.mutate()} disabled={cancel.isPending}>
              Kampanyayı iptal et
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

function Num({ label, value, tone }: { label: string; value: number; tone?: "consent" }) {
  return (
    <div>
      <dt className="text-[13px] text-ink-2">{label}</dt>
      <dd className={cn("mt-1 font-cond text-[28px] leading-none font-semibold", tone === "consent" && "text-consent")}>
        {fmtNum(value)}
      </dd>
    </div>
  );
}

function StatsView({ id, stats, campaignStatus }: { id: string; stats: Stats; campaignStatus: string }) {
  const running = campaignStatus === "RUNNING";
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const SIZE = 50;
  const recipients = useQuery({
    queryKey: ["campaign", id, "recipients", campaignStatus, status, page],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/campaigns/{campaign_id}/recipients", {
          params: {
            path: { campaign_id: id },
            query: { ...(status ? { status: status as Schemas["RecipientStatus"] } : {}), limit: SIZE, offset: (page - 1) * SIZE },
          },
        }),
      ),
    placeholderData: keepPreviousData,
    refetchInterval: running ? 5000 : false,
  });
  const processed = stats.total - stats.pending;
  const steps = [
    { label: "Gönderildi", value: stats.sent, of: stats.total },
    { label: "İletildi", value: stats.delivered, of: stats.sent },
    { label: "Okundu", value: stats.read, of: stats.sent },
    { label: "Yanıtladı", value: stats.replied, of: stats.sent },
  ];
  const clicks = Object.entries(stats.button_clicks).sort((a, b) => b[1] - a[1]);

  return (
    <div className="space-y-6">
      <Section title={running ? "Gönderim sürüyor" : "Sonuç"}>
        {running ? (
          <div className="mb-5">
            <div className="mb-1.5 flex justify-between text-[13px] text-ink-2">
              <span>
                {fmtNum(processed)} / {fmtNum(stats.total)} alıcı işlendi
              </span>
              <span>{pct(processed, stats.total)}</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-rule-2" role="progressbar" aria-valuenow={processed} aria-valuemax={stats.total}>
              <div className="h-full rounded-full bg-compass transition-[width]" style={{ width: `${stats.total ? (processed / stats.total) * 100 : 0}%` }} />
            </div>
          </div>
        ) : null}
        <dl className="grid grid-cols-2 gap-x-6 gap-y-5 md:grid-cols-4">
          {steps.map((s) => (
            <div key={s.label}>
              <dt className="text-[13px] text-ink-2">{s.label}</dt>
              <dd className="mt-1 flex items-baseline gap-2">
                <span className="font-cond text-[28px] leading-none font-semibold">{fmtNum(s.value)}</span>
                <span className="text-[13px] text-ink-3">{pct(s.value, s.of)}</span>
              </dd>
            </div>
          ))}
        </dl>
        <p className="mt-5 border-t border-rule-2 pt-3 text-[13px] text-ink-2">
          Toplam {fmtNum(stats.total)} alıcı. İletilemeyen {fmtNum(stats.failed)}, rıza olmadığı için atlanan{" "}
          {fmtNum(stats.skipped_no_consent)}, numarası geçersiz {fmtNum(stats.skipped_invalid)}
          {stats.pending ? `, sırada bekleyen ${fmtNum(stats.pending)}` : ""}.
        </p>
      </Section>

      {clicks.length ? (
        <Section title="Buton tıklamaları">
          <ul className="space-y-2.5">
            {clicks.map(([label, n]) => (
              <li key={label} className="grid grid-cols-[minmax(0,180px)_minmax(0,1fr)_60px] items-center gap-3 text-sm">
                <span className="truncate">{label}</span>
                <span className="h-2 overflow-hidden rounded-full bg-rule-2">
                  <span className="block h-full rounded-full bg-compass" style={{ width: `${(n / clicks[0][1]) * 100}%` }} />
                </span>
                <span className="text-right">{fmtNum(n)}</span>
              </li>
            ))}
          </ul>
        </Section>
      ) : null}

      <div>
        <div className="mb-2 flex items-center justify-between gap-3">
          <h2 className="font-cond text-[17px] font-semibold">Alıcılar</h2>
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} className="w-52" aria-label="Alıcı durumu">
            <option value="">Tüm durumlar</option>
            {Object.entries(RECIPIENT_STATUS).map(([k, v]) => (
              <option key={k} value={k}>
                {v.label}
              </option>
            ))}
          </Select>
        </div>
        {recipients.isPending ? (
          <Spinner />
        ) : recipients.error ? (
          <ErrorNote error={recipients.error} />
        ) : recipients.data.items.length === 0 ? (
          <Empty title="Bu durumda alıcı yok" />
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>Üye</Th>
                  <Th>Durum</Th>
                  <Th>Gönderim</Th>
                  <Th>Okunma</Th>
                  <Th>Buton</Th>
                  <Th>Hata</Th>
                </tr>
              </thead>
              <tbody>
                {recipients.data.items.map((r) => {
                  const rs = RECIPIENT_STATUS[r.status];
                  const err = r.last_error as { message?: string; code?: number; title?: string } | null;
                  return (
                    <Tr key={r.id}>
                      <Td>
                        <Link href={`/uyeler/${r.member_id}`} className="hover:text-compass">
                          {r.member_name ?? "Anonim üye"}
                        </Link>
                      </Td>
                      <Td>
                        <Badge tone={rs?.tone}>{rs?.label ?? r.status}</Badge>
                      </Td>
                      <Td className="whitespace-nowrap">{fmtDateTime(r.sent_at)}</Td>
                      <Td className="whitespace-nowrap">{fmtDateTime(r.read_at)}</Td>
                      <Td>{r.button_payload ?? "–"}</Td>
                      <Td className="max-w-[260px] text-[13px] text-error">
                        {err ? `${err.code ? `${err.code}: ` : ""}${err.message ?? err.title ?? ""}` : ""}
                        {r.attempts > 1 ? <span className="block text-ink-3">{r.attempts} deneme</span> : null}
                      </Td>
                    </Tr>
                  );
                })}
              </tbody>
            </Table>
            <Pager page={page} size={SIZE} total={recipients.data.total} onPage={setPage} />
          </>
        )}
      </div>
    </div>
  );
}
