"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Pager, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { CAMPAIGN_STATUS } from "@/lib/labels";
import { fmtDateTime } from "@/lib/utils";

const SIZE = 30;

export function CampaignsPage() {
  const { can } = useAuth();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["campaigns", status, page],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/campaigns", {
          params: {
            query: {
              ...(status ? { status: status as Schemas["CampaignStatus"] } : {}),
              limit: SIZE,
              offset: (page - 1) * SIZE,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.items.some((c) => c.status === "RUNNING") ? 5000 : false),
  });
  const templates = useQuery({ queryKey: ["templates", ""], queryFn: () => unwrap(api.GET("/api/v1/templates")) });
  const tplName = (id: string) => templates.data?.find((t) => t.id === id)?.name ?? "";

  return (
    <>
      <PageHeader
        title="Kampanyalar"
        description="Toplu WhatsApp gönderimleri. Rıza vermemiş üyeler gönderimden önce ve gönderim sırasında yeniden kontrol edilip atlanır."
        actions={
          can("campaign:send") ? (
            <Button size="sm" variant="primary" asChild>
              <Link href="/kampanyalar/yeni">
                <Plus /> Yeni kampanya
              </Link>
            </Button>
          ) : null
        }
      />
      <div className="mb-4">
        <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} className="w-56" aria-label="Duruma göre süz">
          <option value="">Tüm durumlar</option>
          {Object.entries(CAMPAIGN_STATUS).map(([k, v]) => (
            <option key={k} value={k}>
              {v.label}
            </option>
          ))}
        </Select>
      </div>
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : q.data.items.length === 0 ? (
        <Empty
          title="Kampanya yok"
          action={
            can("campaign:send") ? (
              <Button variant="primary" asChild>
                <Link href="/kampanyalar/yeni">Kampanya oluştur</Link>
              </Button>
            ) : undefined
          }
        >
          Onaylı bir şablon ve hedef kitle seçerek ilk kampanyanızı hazırlayın.
        </Empty>
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>Kampanya</Th>
                <Th>Şablon</Th>
                <Th>Durum</Th>
                <Th>Zaman</Th>
              </tr>
            </thead>
            <tbody>
              {q.data.items.map((c) => {
                const st = CAMPAIGN_STATUS[c.status];
                return (
                  <Tr key={c.id} className="hover:bg-paper/70">
                    <Td>
                      <Link href={`/kampanyalar/${c.id}`} className="font-medium hover:text-compass">
                        {c.name}
                      </Link>
                    </Td>
                    <Td className="text-ink-2">{tplName(c.template_id)}</Td>
                    <Td>
                      <Badge tone={st?.tone}>{st?.label ?? c.status}</Badge>
                    </Td>
                    <Td className="whitespace-nowrap text-ink-2">
                      {c.status === "SCHEDULED"
                        ? `${fmtDateTime(c.scheduled_at)} için`
                        : c.completed_at
                          ? `${fmtDateTime(c.completed_at)} bitti`
                          : c.started_at
                            ? `${fmtDateTime(c.started_at)} başladı`
                            : `${fmtDateTime(c.created_at)} oluşturuldu`}
                    </Td>
                  </Tr>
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
