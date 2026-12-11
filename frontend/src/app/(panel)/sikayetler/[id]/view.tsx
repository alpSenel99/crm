"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Mail, MessageSquare, SendHorizontal } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { InboundMedia, Thread } from "@/components/wa/bubble";
import { BackLink } from "@/components/ui/back-link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/field";
import { ErrorNote, PageHeader, Section, Spinner } from "@/components/ui/page";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { COMPLAINT_STATUS, URGENCY_LABEL } from "@/lib/labels";
import { fmtDateTime, fmtPhone } from "@/lib/utils";

type Complaint = Schemas["ComplaintDetail"];
type Status = Schemas["ComplaintStatus"];

export function ComplaintDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useAuth();
  const qc = useQueryClient();
  const [forwardOpen, setForwardOpen] = useState(false);

  const q = useQuery({
    queryKey: ["complaint", id],
    queryFn: () => unwrap(api.GET("/api/v1/complaints/{complaint_id}", { params: { path: { complaint_id: id } } })),
  });

  /** İşlem sonrası önbelleği günceller; durum haberi gitmediyse uyarı gösterir. */
  const applied = (c: Complaint, done: string) => {
    qc.setQueryData(["complaint", id], c);
    qc.invalidateQueries({ queryKey: ["complaints"] });
    qc.invalidateQueries({ queryKey: ["complaints-summary"] });
    qc.invalidateQueries({ queryKey: ["conversation", c.conversation_id] });
    toast.success(done);
    if (c.warning) toast.warning(c.warning, { duration: 10_000 });
  };

  const setStatus = useMutation({
    mutationFn: (status: Status) =>
      unwrap(api.PATCH("/api/v1/complaints/{complaint_id}", { params: { path: { complaint_id: id } }, body: { status } })),
    onSuccess: (c) => applied(c, "Durum güncellendi"),
    onError: (e) => toast.error(e.message),
  });

  if (q.isPending) return <Spinner />;
  if (q.error) return <ErrorNote error={q.error} />;
  const c = q.data;
  const st = COMPLAINT_STATUS[c.status];
  const manage = can("complaint:manage");

  return (
    <>
      <PageHeader
        back={<BackLink href="/sikayetler">Şikâyetler</BackLink>}
        title={c.category ?? "Şikâyet"}
        description={c.summary}
        actions={
          <>
            <Badge tone={st?.tone}>{st?.label ?? c.status}</Badge>
            {manage ? (
              <Button size="sm" variant="primary" onClick={() => setForwardOpen(true)} disabled={c.status === "CLOSED"}>
                <Mail /> Mercie ilet
              </Button>
            ) : null}
          </>
        }
      />
      {c.needs_review ? (
        <p className="mb-5 rounded-[10px] border border-rule bg-surface px-3 py-2 text-[13.5px]">
          <span className="font-semibold">İnceleme bekliyor.</span> {c.review_reason ?? ""}
        </p>
      ) : null}
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="flex min-w-0 flex-col gap-5">
          <ConversationSection complaint={c} />
          {c.evidence?.length ? (
            <Section title="Kanıt dosyaları">
              <div className="flex flex-wrap gap-3">
                {c.evidence.map((e) => (
                  <div key={e.id} className="max-w-[220px]">
                    <InboundMedia kind={e.mime_type.startsWith("video/") ? "video" : "image"} assetId={e.id} error={null} />
                    <p className="mt-1 truncate text-[12px] text-ink-3">{e.original_filename}</p>
                  </div>
                ))}
              </div>
            </Section>
          ) : null}
        </div>
        <div className="flex flex-col gap-5">
          <Section title="Yapay zekâ analizi">
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-[13.5px]">
              <dt className="text-ink-3">Kategori</dt>
              <dd>{c.category ?? "–"}</dd>
              <dt className="text-ink-3">Yer</dt>
              <dd>{[c.neighborhood, c.location_text].filter(Boolean).join(", ") || "–"}</dd>
              <dt className="text-ink-3">Aciliyet</dt>
              <dd className={c.urgency === "HIGH" ? "font-semibold text-compass-ink" : undefined}>{URGENCY_LABEL[c.urgency]}</dd>
              <dt className="text-ink-3">Güven puanı</dt>
              <dd>{c.ai_confidence == null ? "–" : `%${Math.round(c.ai_confidence * 100)}`}</dd>
              <dt className="text-ink-3">Vatandaş</dt>
              <dd>
                {c.member.full_name}
                <span className="block text-[12.5px] text-ink-3">{fmtPhone(c.member.phone)}</span>
              </dd>
              <dt className="text-ink-3">Tarih</dt>
              <dd>{fmtDateTime(c.created_at)}</dd>
              {c.authority_name ? (
                <>
                  <dt className="text-ink-3">Mercii</dt>
                  <dd>
                    {c.authority_name}
                    {c.forwarded_at ? <span className="block text-[12.5px] text-ink-3">İletildi: {fmtDateTime(c.forwarded_at)}</span> : null}
                  </dd>
                </>
              ) : null}
            </dl>
          </Section>
          {manage ? (
            <Section title="Durum">
              <Field
                label="Şikâyetin durumu"
                htmlFor="c-status"
                hint="İletildi, cevap geldi ve çözüldü durumlarında vatandaşa WhatsApp'tan haber gider."
              >
                <Select
                  id="c-status"
                  value={c.status}
                  disabled={setStatus.isPending}
                  onChange={(e) => setStatus.mutate(e.target.value as Status)}
                >
                  {Object.entries(COMPLAINT_STATUS).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v.label}
                    </option>
                  ))}
                </Select>
              </Field>
            </Section>
          ) : null}
          {can("inbox:reply") ? <ReplySection key={c.draft_reply ?? ""} complaint={c} onDone={(x) => applied(x, "Cevap vatandaşa gönderildi")} /> : null}
        </div>
      </div>
      {forwardOpen ? <ForwardDialog complaint={c} onClose={() => setForwardOpen(false)} onDone={(x) => applied(x, "Şikâyet mercie iletildi")} /> : null}
    </>
  );
}

function ConversationSection({ complaint }: { complaint: Complaint }) {
  const convId = complaint.conversation_id;
  const q = useQuery({
    queryKey: ["conversation", convId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/inbox/conversations/{conv_id}", { params: { path: { conv_id: convId! }, query: { limit: 50 } } })),
    enabled: !!convId,
    refetchInterval: 10_000,
    retry: false,
  });
  return (
    <Section
      title="Konuşma"
      actions={
        convId ? (
          <Link href={`/gelen-kutusu?k=${convId}`} className="inline-flex items-center gap-1 text-[13px] text-ink-2 hover:text-ink">
            <MessageSquare className="size-3.5" /> Gelen kutusunda aç
          </Link>
        ) : null
      }
    >
      {!convId ? (
        <p className="text-sm text-ink-3">Bu şikâyete bağlı konuşma yok.</p>
      ) : q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : (
        <div className="max-h-[520px] overflow-y-auto rounded-[10px] bg-wa-chat px-3 py-3">
          {q.data.messages.length ? <Thread messages={q.data.messages} /> : <p className="text-center text-sm text-ink-3">Henüz mesaj yok.</p>}
        </div>
      )}
    </Section>
  );
}

function ReplySection({ complaint, onDone }: { complaint: Complaint; onDone: (c: Complaint) => void }) {
  const [text, setText] = useState(complaint.draft_reply ?? "");
  const send = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/complaints/{complaint_id}/reply", { params: { path: { complaint_id: complaint.id } }, body: { text } })),
    onSuccess: onDone,
    onError: (e) => toast.error(e.message),
  });
  const open = complaint.service_window_open;
  return (
    <Section title="Cevap taslağı">
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim()) send.mutate();
        }}
      >
        <Textarea
          aria-label="Cevap taslağı"
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={5}
          placeholder="Vatandaşa gidecek cevabı yazın."
        />
        {!open ? (
          <p className="flex items-center gap-1 text-[12.5px] text-ink-3">
            <Clock className="size-3.5" /> 24 saatlik görüşme penceresi kapalı. Serbest metin gönderilemez; durum güncellemeleri şablonla gider.
          </p>
        ) : null}
        <div className="flex justify-end">
          <Button type="submit" variant="primary" size="sm" disabled={!open || !text.trim() || send.isPending}>
            <SendHorizontal /> Vatandaşa gönder
          </Button>
        </div>
      </form>
    </Section>
  );
}

function ForwardDialog({
  complaint,
  onClose,
  onDone,
}: {
  complaint: Complaint;
  onClose: () => void;
  onDone: (c: Complaint) => void;
}) {
  const authorities = useQuery({
    queryKey: ["authorities"],
    queryFn: () => unwrap(api.GET("/api/v1/authorities")),
  });
  const [authorityId, setAuthorityId] = useState(complaint.authority_id ?? "");
  const [subject, setSubject] = useState(complaint.email_subject ?? (complaint.category ? `${complaint.category} şikâyeti` : "Vatandaş şikâyeti"));
  const [body, setBody] = useState(complaint.email_body ?? complaint.summary);
  const [identity, setIdentity] = useState(false);
  const [consent, setConsent] = useState(false);

  const send = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/complaints/{complaint_id}/forward", {
          params: { path: { complaint_id: complaint.id } },
          body: {
            authority_id: authorityId,
            subject,
            body,
            include_identity: identity,
            identity_consent_confirmed: identity && consent,
          },
        }),
      ),
    onSuccess: (c) => {
      onDone(c);
      onClose();
    },
  });
  const active = (authorities.data ?? []).filter((a) => a.is_active);
  const chosen = active.find((a) => a.id === authorityId);
  const ready = !!chosen && subject.trim() && body.trim() && (!identity || consent);

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent
        title="Mercie ilet"
        description="Şikâyet seçilen merciin kayıtlı e-posta adresine gönderilir. Kanıt dosyaları e-postaya eklenir."
      >
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (ready) send.mutate();
          }}
        >
          <Field label="Mercii" htmlFor="f-authority" hint={chosen ? chosen.email : undefined}>
            <Select id="f-authority" required value={authorityId} onChange={(e) => setAuthorityId(e.target.value)}>
              <option value="">Mercii seçin</option>
              {active.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </Select>
          </Field>
          {authorities.data && active.length === 0 ? (
            <p className="text-[13px] text-ink-3">
              Etkin mercii yok. Önce <Link href="/merciler" className="underline">Merciler</Link> sayfasından ekleyin.
            </p>
          ) : null}
          <Field label="Konu" htmlFor="f-subject">
            <Input id="f-subject" required value={subject} onChange={(e) => setSubject(e.target.value)} />
          </Field>
          <Field label="E-posta metni" htmlFor="f-body">
            <Textarea id="f-body" required rows={8} value={body} onChange={(e) => setBody(e.target.value)} />
          </Field>
          <div className="flex flex-col gap-2">
            <Checkbox
              label="Vatandaşın kimliğini ekle"
              checked={identity}
              onChange={(e) => {
                setIdentity(e.target.checked);
                if (!e.target.checked) setConsent(false);
              }}
            />
            {identity ? (
              <Checkbox
                className="ml-6"
                label="Vatandaş adının iletilmesine izin verdi"
                checked={consent}
                onChange={(e) => setConsent(e.target.checked)}
              />
            ) : (
              <p className="text-[12.5px] text-ink-3">Vatandaşın adı ve telefonu e-postaya eklenmez.</p>
            )}
          </div>
          {send.error ? <ErrorNote error={send.error} /> : null}
          <DialogFooter className="mt-1">
            <Button variant="ghost" onClick={onClose}>
              Vazgeç
            </Button>
            <Button type="submit" variant="primary" disabled={!ready || send.isPending}>
              <Mail /> Mercie ilet
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
