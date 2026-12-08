"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { type TrafficDay, TrafficChart } from "@/components/charts/traffic-chart";
import { firstAllowed } from "@/components/shell/nav";
import { Badge } from "@/components/ui/badge";
import { Empty, ErrorNote, PageHeader, Section, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { api, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { CAMPAIGN_STATUS } from "@/lib/labels";
import { fmtDate, fmtNum, pct } from "@/lib/utils";

type Overview = {
  members: { total: number; opted_in: number; new_30d: number; opt_outs_30d: number };
  traffic: TrafficDay[];
  districts: { name: string; members: number; opted_in: number }[];
  campaigns: {
    id: string;
    name: string;
    status: string;
    created_at: string;
    total: number;
    sent: number;
    read: number;
    failed: number;
    skipped_no_consent: number;
  }[];
  pending_volunteer_applications: number;
};

export function OverviewPage() {
  const { can } = useAuth();
  const router = useRouter();
  const allowed = can("report:read");
  useEffect(() => {
    if (!allowed) router.replace(firstAllowed(can));
  }, [allowed, can, router]);

  const q = useQuery({
    queryKey: ["reports-overview"],
    queryFn: async () =>
      (await unwrap(api.GET("/api/v1/reports/overview", { params: { query: { days: 14 } } }))) as unknown as Overview,
    enabled: allowed,
  });

  if (!allowed) return null;
  const d = q.data;

  return (
    <>
      <PageHeader title="Genel bakış" description="Yetki alanınızdaki üyeler ve son iki haftanın WhatsApp trafiği." />
      {q.isPending ? <Spinner /> : q.error ? <ErrorNote error={q.error} /> : d ? (
        <div className="space-y-6">
          <dl className="grid grid-cols-2 overflow-hidden rounded-[10px] border border-rule bg-surface md:grid-cols-4">
            <Figure label="Kayıtlı üye" value={fmtNum(d.members.total)} />
            <Figure
              label="WhatsApp rızası veren"
              value={fmtNum(d.members.opted_in)}
              note={`Üyelerin ${pct(d.members.opted_in, d.members.total)}`}
            />
            <Figure label="Son 30 günde eklenen" value={fmtNum(d.members.new_30d)} />
            <Figure
              label="Son 30 günde rızasını geri çeken"
              value={fmtNum(d.members.opt_outs_30d)}
              note="DURDUR yazanlar ve elle geri çekilenler"
            />
          </dl>

          {d.pending_volunteer_applications > 0 ? (
            <Link
              href="/gorevler?sekme=basvurular"
              className="flex items-center justify-between rounded-[10px] border border-warn/30 bg-warn-wash px-4 py-3 text-sm text-warn hover:border-warn/60"
            >
              <span>
                <strong className="font-semibold">{fmtNum(d.pending_volunteer_applications)} gönüllü başvurusu</strong>{" "}
                henüz kimseye atanmadı.
              </span>
              <span className="font-medium underline-offset-4 hover:underline">Başvuruları aç</span>
            </Link>
          ) : null}

          <Section title="Mesaj trafiği, son 14 gün">
            <TrafficChart data={d.traffic} />
          </Section>

          <div className="grid gap-6 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
            <div>
              <h2 className="mb-2 font-cond text-[17px] font-semibold">En çok üyesi olan ilçeler</h2>
              {d.districts.length ? (
                <Table>
                  <thead>
                    <tr>
                      <Th>İlçe</Th>
                      <Th className="text-right">Üye</Th>
                      <Th className="text-right">Rıza oranı</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.districts.map((r) => (
                      <Tr key={r.name}>
                        <Td>{r.name}</Td>
                        <Td className="text-right">{fmtNum(r.members)}</Td>
                        <Td className="text-right">
                          <RateBar part={r.opted_in} whole={r.members} />
                        </Td>
                      </Tr>
                    ))}
                  </tbody>
                </Table>
              ) : (
                <Empty title="Henüz ilçeye bağlı üye yok" />
              )}
            </div>
            <div>
              <div className="mb-2 flex items-baseline justify-between">
                <h2 className="font-cond text-[17px] font-semibold">Son kampanyalar</h2>
                {can("campaign:read") ? (
                  <Link href="/kampanyalar" className="text-[13px] text-compass hover:underline">
                    Tüm kampanyalar
                  </Link>
                ) : null}
              </div>
              {d.campaigns.length ? (
                <Table>
                  <thead>
                    <tr>
                      <Th>Kampanya</Th>
                      <Th>Durum</Th>
                      <Th className="text-right">Gönderilen</Th>
                      <Th className="text-right">Okunma</Th>
                      <Th className="text-right">Rızasız atlanan</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.campaigns.map((c) => {
                      const st = CAMPAIGN_STATUS[c.status];
                      return (
                        <Tr key={c.id}>
                          <Td>
                            <Link href={`/kampanyalar/${c.id}`} className="font-medium hover:text-compass">
                              {c.name}
                            </Link>
                            <div className="text-[12.5px] text-ink-3">{fmtDate(c.created_at)}</div>
                          </Td>
                          <Td>
                            <Badge tone={st?.tone}>{st?.label ?? c.status}</Badge>
                          </Td>
                          <Td className="text-right">
                            {fmtNum(c.sent)} / {fmtNum(c.total)}
                          </Td>
                          <Td className="text-right">{pct(c.read, c.sent)}</Td>
                          <Td className="text-right">{fmtNum(c.skipped_no_consent)}</Td>
                        </Tr>
                      );
                    })}
                  </tbody>
                </Table>
              ) : (
                <Empty title="Henüz kampanya yok">Onaylı bir şablonla ilk kampanyanızı oluşturabilirsiniz.</Empty>
              )}
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}

function Figure({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="border-rule-2 px-5 py-4 not-last:border-r max-md:nth-[2]:border-r-0 max-md:nth-[-n+2]:border-b">
      <dt className="text-[13px] text-ink-2">{label}</dt>
      <dd className="mt-1 font-cond text-[30px] leading-none font-semibold">{value}</dd>
      {note ? <dd className="mt-1.5 text-[12.5px] text-ink-3">{note}</dd> : null}
    </div>
  );
}

function RateBar({ part, whole }: { part: number; whole: number }) {
  const ratio = whole ? part / whole : 0;
  return (
    <span className="inline-flex items-center gap-2">
      <span className="hidden h-1.5 w-16 overflow-hidden rounded-full bg-rule-2 sm:block" aria-hidden>
        <span className="block h-full rounded-full bg-consent" style={{ width: `${ratio * 100}%` }} />
      </span>
      <span className="w-10 text-right">{pct(part, whole)}</span>
    </span>
  );
}
