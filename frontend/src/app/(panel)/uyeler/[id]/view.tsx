"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, FileJson, MessageSquare, Pencil, Trash2, UserX } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { AnonymizeDialog, downloadKvkkExport } from "@/components/members/kvkk-actions";
import { MemberForm, toUpdateBody } from "@/components/members/member-form";
import { TagInput } from "@/components/members/tag-input";
import { Thread } from "@/components/wa/bubble";
import { Badge, ConsentMark } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field, Textarea } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Section, Spinner } from "@/components/ui/page";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useFacets } from "@/lib/hooks";
import { MEMBERSHIP } from "@/lib/labels";
import { fmtDate, fmtDateTime, fmtPhone } from "@/lib/utils";

export function MemberDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useAuth();
  const router = useRouter();
  const qc = useQueryClient();
  const facets = useFacets();
  const [editing, setEditing] = useState(false);
  const [consentOpen, setConsentOpen] = useState(false);
  const [anonOpen, setAnonOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);

  const q = useQuery({
    queryKey: ["member", id],
    queryFn: () => unwrap(api.GET("/api/v1/members/{member_id}", { params: { path: { member_id: id } } })),
  });
  const messages = useQuery({
    queryKey: ["member", id, "messages"],
    queryFn: () =>
      unwrap(api.GET("/api/v1/members/{member_id}/messages", { params: { path: { member_id: id }, query: { limit: 100 } } })),
    enabled: can("inbox:read"),
  });

  const onSaved = (m: Schemas["MemberOut"]) => {
    qc.setQueryData(["member", id], m);
    qc.invalidateQueries({ queryKey: ["members"] });
  };
  const update = useMutation({
    mutationFn: (body: Schemas["MemberUpdate"]) =>
      unwrap(api.PATCH("/api/v1/members/{member_id}", { params: { path: { member_id: id } }, body })),
    onSuccess: (m) => {
      onSaved(m);
      setEditing(false);
      toast.success("Üye bilgileri kaydedildi");
    },
  });
  const tags = useMutation({
    mutationFn: (body: Schemas["TagsChange"]) =>
      unwrap(api.POST("/api/v1/members/{member_id}/tags", { params: { path: { member_id: id } }, body })),
    onSuccess: onSaved,
    onError: (e) => toast.error(e.message),
  });
  const del = useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/members/{member_id}", { params: { path: { member_id: id } } })),
    onSuccess: () => {
      toast.success("Üye silindi");
      qc.invalidateQueries({ queryKey: ["members"] });
      router.push("/uyeler");
    },
  });

  const back = (
    <Link href="/uyeler" className="mb-2 inline-flex items-center gap-1 text-[13px] text-ink-2 hover:text-ink">
      <ArrowLeft className="size-3.5" /> Üyeler
    </Link>
  );
  if (q.isPending) return <Spinner />;
  if (q.error) return (<>{back}<ErrorNote error={q.error} /></>);
  const m = q.data;

  return (
    <>
      <PageHeader
        back={back}
        title={m.full_name}
        description={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span>{fmtPhone(m.phone)}</span>
            <span>{[m.district_name, m.province_name].filter(Boolean).join(", ") || "Bölge girilmemiş"}</span>
            <ConsentMark optIn={m.opt_in_status} />
            {m.is_deleted ? <Badge tone="error">Silinmiş kayıt</Badge> : null}
          </span>
        }
        actions={
          <>
            {can("member:write") && !m.is_deleted ? (
              <Button size="sm" onClick={() => setEditing(true)}>
                <Pencil /> Düzenle
              </Button>
            ) : null}
            {can("inbox:read") ? (
              <Button size="sm" asChild>
                <Link href={`/gelen-kutusu?uye=${m.id}`}>
                  <MessageSquare /> Konuşmayı aç
                </Link>
              </Button>
            ) : null}
          </>
        }
      />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_420px]">
        <div className="space-y-6">
          <Section title="Üyelik bilgileri">
            <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
              <Item label="Üyelik durumu">{MEMBERSHIP[m.membership_status] ?? m.membership_status}</Item>
              <Item label="Üye numarası">{m.membership_no ?? "–"}</Item>
              <Item label="Üyelik tarihi">{fmtDate(m.membership_date)}</Item>
              <Item label="Mahalle">{m.neighborhood ?? "–"}</Item>
              <Item label="Teşkilat görevi">{m.role_title ?? "–"}</Item>
              <Item label="İlgi alanları">{m.interests.length ? m.interests.join(", ") : "–"}</Item>
              <Item label="Kayıt tarihi">{fmtDate(m.created_at)}</Item>
            </dl>
          </Section>

          <Section title="Etiketler">
            {can("member:write") && !m.is_deleted ? (
              <TagInput
                value={m.tags}
                suggestions={facets.data?.tags}
                onChange={(next) => {
                  const add = next.filter((t) => !m.tags.includes(t));
                  const remove = m.tags.filter((t) => !next.includes(t));
                  tags.mutate({ add, remove });
                }}
              />
            ) : m.tags.length ? (
              <p className="text-sm">{m.tags.join(", ")}</p>
            ) : (
              <p className="text-sm text-ink-3">Etiket yok</p>
            )}
          </Section>

          <Section
            title="WhatsApp rızası"
            actions={
              can("member:write") && !m.is_deleted ? (
                <Button size="sm" onClick={() => setConsentOpen(true)}>
                  {m.opt_in_status ? "Rızayı geri çek" : "Rıza kaydet"}
                </Button>
              ) : null
            }
          >
            <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
              <Item label="Durum">
                <ConsentMark optIn={m.opt_in_status} />
              </Item>
              <Item label={m.opt_in_status ? "Rıza tarihi" : "Geri çekilme tarihi"}>
                {fmtDateTime(m.opt_in_status ? m.opt_in_timestamp : m.opt_out_timestamp)}
              </Item>
              <Item label="Kaynak">{m.opt_in_source ?? "–"}</Item>
            </dl>
            <p className="mt-3 text-[13px] text-ink-3">
              Rıza değişiklikleri tarihçeyle saklanır. Üye WhatsApp&apos;tan DURDUR yazarsa rıza otomatik olarak geri çekilir.
            </p>
          </Section>

          {can("member:export") || can("kvkk:erase") || can("member:delete") ? (
            <Section title="KVKK ve kayıt işlemleri">
              <div className="flex flex-wrap gap-2">
                {can("member:export") ? (
                  <Button
                    size="sm"
                    onClick={() =>
                      downloadKvkkExport(m.id, m.full_name).then(
                        () => toast.success("Üyenin tüm verisi indirildi"),
                        (e) => toast.error(e.message),
                      )
                    }
                  >
                    <FileJson /> Bilgi edinme dosyası indir
                  </Button>
                ) : null}
                {can("member:delete") && !m.is_deleted ? (
                  <Button size="sm" variant="danger-outline" onClick={() => setDeleteOpen(true)}>
                    <Trash2 /> Üyeyi sil
                  </Button>
                ) : null}
                {can("kvkk:erase") ? (
                  <Button size="sm" variant="danger-outline" onClick={() => setAnonOpen(true)}>
                    <UserX /> Anonimleştir
                  </Button>
                ) : null}
              </div>
            </Section>
          ) : null}
        </div>

        {can("inbox:read") ? (
          <section className="flex max-h-[720px] min-h-[360px] flex-col overflow-hidden rounded-[12px] border border-rule">
            <h2 className="border-b border-rule bg-surface px-4 py-3 font-cond text-[17px] font-bold">Mesaj geçmişi</h2>
            <div className="flex-1 overflow-y-auto bg-wa-chat p-3">
              {messages.isPending ? (
                <Spinner />
              ) : messages.error ? (
                <ErrorNote error={messages.error} />
              ) : messages.data.length ? (
                <Thread messages={[...messages.data].sort((a, b) => a.created_at.localeCompare(b.created_at))} />
              ) : (
                <Empty title="Bu üyeyle henüz yazışma yok" className="bg-white/70" />
              )}
            </div>
          </section>
        ) : null}
      </div>

      <Dialog open={editing} onOpenChange={setEditing}>
        <DialogContent title="Üye bilgilerini düzenle" className="w-[min(640px,calc(100vw-2rem))]">
          <MemberForm
            initial={m}
            busy={update.isPending}
            error={update.error}
            onCancel={() => setEditing(false)}
            onSubmit={(v) => update.mutate(toUpdateBody(v))}
          />
        </DialogContent>
      </Dialog>
      <ConsentDialog member={m} open={consentOpen} onOpenChange={setConsentOpen} onSaved={onSaved} />
      <AnonymizeDialog memberId={m.id} name={m.full_name} open={anonOpen} onOpenChange={setAnonOpen} />
      <Dialog open={deleteOpen} onOpenChange={setDeleteOpen}>
        <DialogContent
          title="Üyeyi sil"
          description="Kayıt listelerden kalkar ve kampanyalara dahil edilmez. Veriler, anonimleştirilene kadar saklanır."
        >
          {del.error ? <ErrorNote error={del.error} /> : null}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDeleteOpen(false)}>
              Vazgeç
            </Button>
            <Button variant="danger" disabled={del.isPending} onClick={() => del.mutate()}>
              Üyeyi sil
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

function Item({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-[12.5px] text-ink-3">{label}</dt>
      <dd className="mt-0.5">{children}</dd>
    </div>
  );
}

function ConsentDialog({
  member,
  open,
  onOpenChange,
  onSaved,
}: {
  member: Schemas["MemberOut"];
  open: boolean;
  onOpenChange: (v: boolean) => void;
  onSaved: (m: Schemas["MemberOut"]) => void;
}) {
  const [note, setNote] = useState("");
  const optIn = !member.opt_in_status;
  const m = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/members/{member_id}/consent", {
          params: { path: { member_id: member.id } },
          body: { opt_in: optIn, note },
        }),
      ),
    onSuccess: (res) => {
      onSaved(res);
      onOpenChange(false);
      setNote("");
      toast.success(optIn ? "Rıza kaydedildi" : "Rıza geri çekildi");
    },
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title={optIn ? "Rıza kaydet" : "Rızayı geri çek"}
        description={
          optIn
            ? "Üyenin WhatsApp'tan ileti almaya açık rıza verdiğini belgeleyin."
            : "Rıza geri çekildiğinde üyeye kampanya iletisi gönderilmez."
        }
      >
        <Field
          label={optIn ? "Rızanın nasıl alındığı" : "Geri çekilme gerekçesi"}
          htmlFor="consent-note"
          hint={optIn ? "Örnek: telefonla teyit edildi, 4 Aralık" : "Örnek: üye telefonla talep etti"}
        >
          <Textarea id="consent-note" value={note} onChange={(e) => setNote(e.target.value)} className="min-h-16" />
        </Field>
        {m.error ? <ErrorNote error={m.error} className="mt-3" /> : null}
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Vazgeç
          </Button>
          <Button variant={optIn ? "primary" : "danger"} disabled={!note.trim() || m.isPending} onClick={() => m.mutate()}>
            {optIn ? "Rızayı kaydet" : "Rızayı geri çek"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
