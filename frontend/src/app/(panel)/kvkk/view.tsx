"use client";

import { useQuery } from "@tanstack/react-query";
import { Download, Search, UserX } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { AnonymizeDialog, downloadKvkkExport } from "@/components/members/kvkk-actions";
import { ConsentMark } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Section, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useDebounced } from "@/lib/hooks";
import { fmtDateTime, fmtPhone } from "@/lib/utils";

const ACTION_LABEL: Record<string, string> = {
  "kvkk.export": "Veri dökümü verildi",
  "kvkk.erase": "Anonimleştirildi",
  "member.consent_change": "Rıza değişti",
};

export function KvkkPage() {
  const { can } = useAuth();
  const [q, setQ] = useState("");
  const term = useDebounced(q.trim(), 350);
  const [erase, setErase] = useState<{ id: string; name: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const members = useQuery({
    queryKey: ["kvkk-search", term],
    queryFn: () => unwrap(api.GET("/api/v1/members", { params: { query: { q: term, limit: 10 } } })),
    enabled: term.length >= 2,
  });

  const exportFor = async (id: string, name: string) => {
    setBusy(id);
    try {
      await downloadKvkkExport(id, name);
      toast.success("Veri dökümü indirildi; işlem denetim kaydına yazıldı");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Döküm alınamadı");
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader
        title="KVKK işlemleri"
        description="İlgili kişi başvurularını buradan karşılayın: kişinin tüm kayıtlarının dökümünü verin ya da unutulma hakkı talebinde kaydı anonimleştirin. Her işlem gerekçesiyle denetim kaydına yazılır."
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <Section title="Başvuru sahibini bulun">
          <label className="relative block">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-ink-3" aria-hidden />
            <Input
              className="pl-8"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Ad, soyad veya telefon (en az 2 karakter)"
              aria-label="Üye ara"
              autoFocus
            />
          </label>
          <div className="mt-4">
            {term.length < 2 ? (
              <p className="text-sm text-ink-3">
                Başvuruda kimlik doğrulamasını yaptıktan sonra kişiyi telefon numarasıyla aramanız önerilir; aynı ada sahip birden fazla üye olabilir.
              </p>
            ) : members.isPending ? (
              <Spinner />
            ) : members.error ? (
              <ErrorNote error={members.error} />
            ) : members.data.items.length === 0 ? (
              <Empty title="Eşleşen üye yok">Yetki bölgenizin dışındaki üyeler listelenmez.</Empty>
            ) : (
              <Table>
                <thead>
                  <tr>
                    <Th>Üye</Th>
                    <Th>Telefon</Th>
                    <Th>Rıza</Th>
                    <Th className="text-right">İşlem</Th>
                  </tr>
                </thead>
                <tbody>
                  {members.data.items.map((m) => (
                    <Tr key={m.id}>
                      <Td>
                        <Link href={`/uyeler/${m.id}`} className="font-medium hover:text-compass">
                          {m.full_name}
                        </Link>
                      </Td>
                      <Td className="whitespace-nowrap tabular-nums">{fmtPhone(m.phone)}</Td>
                      <Td>
                        <ConsentMark optIn={m.opt_in_status} />
                      </Td>
                      <Td>
                        <div className="flex justify-end gap-1.5">
                          <Button size="sm" variant="secondary" disabled={busy === m.id} onClick={() => exportFor(m.id, m.full_name)}>
                            <Download /> Döküm
                          </Button>
                          {can("kvkk:erase") ? (
                            <Button size="sm" variant="danger-outline" onClick={() => setErase({ id: m.id, name: m.full_name })}>
                              <UserX /> Anonimleştir
                            </Button>
                          ) : null}
                        </div>
                      </Td>
                    </Tr>
                  ))}
                </tbody>
              </Table>
            )}
          </div>
        </Section>
        <div className="flex flex-col gap-6">
          <Section title="Ne yapılır?">
            <dl className="space-y-3 text-sm">
              <div>
                <dt className="font-medium">Döküm (erişim hakkı)</dt>
                <dd className="text-ink-2">Kişisel veriler, rıza geçmişi, etiketler ve mesajlar tek JSON dosyası olarak indirilir. Kişiye güvenli kanaldan iletin.</dd>
              </div>
              <div>
                <dt className="font-medium">Anonimleştirme (unutulma hakkı)</dt>
                <dd className="text-ink-2">
                  Ad, telefon, notlar ve mesaj içerikleri kalıcı olarak silinir; yalnızca kimliksiz sayımlar kalır. Geri alınamaz
                  {can("kvkk:erase") ? "." : "; bu yetki yalnızca genel merkez yöneticisindedir."}
                </dd>
              </div>
              <div>
                <dt className="font-medium">Rıza geri alma</dt>
                <dd className="text-ink-2">Üye DURDUR yazarak ya da şablondaki butonla rızasını kendisi geri alabilir; panelden de üye kartında değiştirilebilir.</dd>
              </div>
            </dl>
          </Section>
          {can("audit:read") ? <RecentKvkk /> : null}
        </div>
      </div>
      {erase ? (
        <AnonymizeDialog
          memberId={erase.id}
          name={erase.name}
          open
          onOpenChange={(v) => !v && setErase(null)}
          onDone={() => members.refetch()}
        />
      ) : null}
    </>
  );
}

function RecentKvkk() {
  const q = useQuery({
    queryKey: ["audit", "kvkk-recent"],
    queryFn: () => unwrap(api.GET("/api/v1/audit-logs", { params: { query: { action: "kvkk.", limit: 8 } } })),
  });
  return (
    <Section
      title="Son KVKK işlemleri"
      actions={
        <Link href="/denetim?islem=kvkk." className="text-[13px] text-compass hover:underline">
          Tümü
        </Link>
      }
    >
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : q.data.items.length === 0 ? (
        <p className="text-sm text-ink-3">Henüz KVKK işlemi yapılmadı.</p>
      ) : (
        <ul className="divide-y divide-rule-2 text-[13px]">
          {q.data.items.map((a) => (
            <li key={a.id} className="py-2">
              <div className="flex justify-between gap-2">
                <span className="font-medium">{ACTION_LABEL[a.action] ?? a.action}</span>
                <span className="whitespace-nowrap text-ink-3">{fmtDateTime(a.created_at)}</span>
              </div>
              <div className="text-ink-2">{a.actor_name ?? "Sistem"}</div>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
