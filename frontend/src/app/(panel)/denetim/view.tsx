"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Fragment, useState } from "react";
import { Field, Input, Select } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Pager, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { api, type Schemas, unwrap } from "@/lib/api";
import { ROLE_LABEL } from "@/lib/labels";
import { fmtDateTime } from "@/lib/utils";

type Log = Schemas["AuditLogOut"];
const SIZE = 50;

/** İşlem adları kod sözlüğünde; panelde Türkçe karşılığı gösterilir, bilinmeyen ad olduğu gibi kalır. */
const ACTION: Record<string, string> = {
  "auth.login": "Giriş yaptı",
  "auth.login_failed": "Başarısız giriş",
  "auth.logout": "Çıkış yaptı",
  "user.create": "Kullanıcı oluşturdu",
  "user.update": "Kullanıcıyı güncelledi",
  "user.role_change": "Rol değiştirdi",
  "user.deactivate": "Kullanıcıyı pasifleştirdi",
  "member.view": "Üye kartını açtı",
  "member.create": "Üye ekledi",
  "member.update": "Üyeyi güncelledi",
  "member.delete": "Üyeyi sildi",
  "member.import": "İçe aktarma yaptı",
  "member.export": "Üye listesi dışa aktardı",
  "member.consent_change": "Rıza durumunu değiştirdi",
  "kvkk.export": "KVKK veri dökümü verdi",
  "kvkk.erase": "Üyeyi anonimleştirdi",
  "template.create": "Şablon oluşturdu",
  "template.update": "Şablonu güncelledi",
  "template.submit": "Şablonu onaya gönderdi",
  "campaign.create": "Kampanya oluşturdu",
  "campaign.send": "Kampanyayı başlattı",
  "campaign.pause": "Kampanyayı duraklattı",
  "campaign.resume": "Kampanyayı sürdürdü",
  "campaign.cancel": "Kampanyayı iptal etti",
  "message.send_template": "Şablon mesajı gönderdi",
  "conversation.assign": "Sohbet atadı",
  "flow.create": "Akış oluşturdu",
  "flow.update": "Akışı güncelledi",
  "flow.publish": "Akışı yayınladı",
  "flow.activate": "Akışı etkinleştirdi/durdurdu",
  "flow.delete": "Akışı sildi",
  "media.upload": "Medya yükledi",
};

const ENTITY: Record<string, string> = {
  member: "Üye",
  user: "Kullanıcı",
  campaign: "Kampanya",
  template: "Şablon",
  flow: "Akış",
  conversation: "Sohbet",
  media: "Medya",
  message: "Mesaj",
  import_job: "İçe aktarma",
};

const GROUPS: [string, string][] = [
  ["", "Tüm işlemler"],
  ["auth.", "Oturum"],
  ["user.", "Kullanıcılar"],
  ["member.", "Üyeler"],
  ["kvkk.", "KVKK"],
  ["template.", "Şablonlar"],
  ["campaign.", "Kampanyalar"],
  ["message.", "Mesajlar"],
  ["conversation.", "Gelen kutusu"],
  ["flow.", "Akışlar"],
];

function entityLink(l: Log) {
  if (!l.entity_id) return null;
  if (l.entity_type === "member") return `/uyeler/${l.entity_id}`;
  if (l.entity_type === "campaign") return `/kampanyalar/${l.entity_id}`;
  if (l.entity_type === "template") return `/sablonlar/${l.entity_id}`;
  if (l.entity_type === "flow") return `/akislar/${l.entity_id}`;
  return null;
}

export function AuditPage() {
  const params = useSearchParams();
  const [action, setAction] = useState(params.get("islem") ?? "");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const q = useQuery({
    queryKey: ["audit", action, from, to, page],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/audit-logs", {
          params: {
            query: {
              action: action || undefined,
              date_from: from ? new Date(`${from}T00:00:00`).toISOString() : undefined,
              date_to: to ? new Date(new Date(`${to}T00:00:00`).getTime() + 86_400_000).toISOString() : undefined,
              limit: SIZE,
              offset: (page - 1) * SIZE,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <PageHeader
        title="Denetim kaydı"
        description="Panelde yapılan her işlem kimin, ne zaman ve hangi IP'den yaptığıyla birlikte saklanır. Kayıtlar değiştirilemez ve silinemez; yetki bölgenizdekileri görürsünüz."
      />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Field label="İşlem türü" htmlFor="a-act" className="w-52">
          <Select
            id="a-act"
            value={action}
            onChange={(e) => {
              setAction(e.target.value);
              setPage(1);
            }}
          >
            {GROUPS.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Başlangıç" htmlFor="a-from" className="w-44">
          <Input id="a-from" type="date" value={from} onChange={(e) => (setFrom(e.target.value), setPage(1))} />
        </Field>
        <Field label="Bitiş" htmlFor="a-to" className="w-44">
          <Input id="a-to" type="date" value={to} onChange={(e) => (setTo(e.target.value), setPage(1))} />
        </Field>
      </div>
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : q.data.items.length === 0 ? (
        <Empty title="Bu filtrelerle kayıt yok" />
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th className="w-8" />
                <Th>Zaman</Th>
                <Th>Kim</Th>
                <Th>İşlem</Th>
                <Th>Kayıt</Th>
                <Th>IP</Th>
              </tr>
            </thead>
            <tbody>
              {q.data.items.map((l) => {
                const hasDetail = l.before != null || l.after != null;
                const href = entityLink(l);
                return (
                  <Fragment key={l.id}>
                    <Tr>
                      <Td>
                        {hasDetail ? (
                          <button
                            type="button"
                            className="rounded p-0.5 text-ink-3 hover:bg-rule-2 hover:text-ink"
                            aria-expanded={open === l.id}
                            aria-label="Ayrıntıyı göster"
                            onClick={() => setOpen(open === l.id ? null : l.id)}
                          >
                            {open === l.id ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
                          </button>
                        ) : null}
                      </Td>
                      <Td className="whitespace-nowrap text-[13px] tabular-nums">{fmtDateTime(l.created_at)}</Td>
                      <Td>
                        <div>{l.actor_name ?? "Sistem"}</div>
                        <div className="text-[12px] text-ink-3">{l.actor_role === "SYSTEM" ? "Otomatik işlem" : (ROLE_LABEL[l.actor_role] ?? l.actor_role)}</div>
                      </Td>
                      <Td>
                        <div className={l.action === "auth.login_failed" || l.action === "kvkk.erase" ? "text-error" : ""}>
                          {ACTION[l.action] ?? l.action}
                        </div>
                        <div className="font-mono text-[11px] text-ink-3">{l.action}</div>
                      </Td>
                      <Td className="text-[13px]">
                        {href ? (
                          <Link href={href} className="text-compass hover:underline">
                            {ENTITY[l.entity_type ?? ""] ?? l.entity_type}
                          </Link>
                        ) : (
                          <span className="text-ink-2">{l.entity_type ? (ENTITY[l.entity_type] ?? l.entity_type) : "—"}</span>
                        )}
                      </Td>
                      <Td className="font-mono text-[12px] text-ink-2">{l.ip ?? "—"}</Td>
                    </Tr>
                    {open === l.id ? (
                      <tr className="bg-paper/60">
                        <td />
                        <td colSpan={5} className="px-3 py-3">
                          <div className="grid gap-3 md:grid-cols-2">
                            <Json title="Önce" value={l.before} />
                            <Json title="Sonra" value={l.after} />
                          </div>
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </Table>
          <Pager page={page} size={SIZE} total={q.data.total} onPage={setPage} />
        </>
      )}
    </>
  );
}

function Json({ title, value }: { title: string; value: unknown }) {
  return (
    <div className="min-w-0">
      <p className="mb-1 text-[12px] font-medium text-ink-2">{title}</p>
      <pre className="max-h-64 overflow-auto rounded-[10px] border border-rule bg-surface p-2 text-[12px] leading-relaxed">
        {value == null ? "—" : JSON.stringify(value, null, 2)}
      </pre>
    </div>
  );
}
