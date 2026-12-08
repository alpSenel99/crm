"use client";

import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { TEMPLATE_CATEGORY, TEMPLATE_STATUS } from "@/lib/labels";
import { fmtDate } from "@/lib/utils";

const KIND: Record<string, string> = { TEXT: "Metin", IMAGE: "Görselli", VIDEO: "Videolu", CAROUSEL: "Kart dizisi" };

export function TemplatesPage() {
  const { can } = useAuth();
  const [status, setStatus] = useState<string>("");
  const q = useQuery({
    queryKey: ["templates", status],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/templates", {
          params: { query: status ? { status: status as Schemas["TemplateStatus"] } : {} },
        }),
      ),
  });
  return (
    <>
      <PageHeader
        title="Şablonlar"
        description="Kampanyalar yalnızca Meta'nın onayladığı şablonlarla gönderilir. 24 saatlik pencere dışındaki ilk mesaj da şablonla başlar."
        actions={
          can("template:manage") ? (
            <Button size="sm" variant="primary" asChild>
              <Link href="/sablonlar/yeni">
                <Plus /> Yeni şablon
              </Link>
            </Button>
          ) : null
        }
      />
      <div className="mb-4">
        <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-56" aria-label="Duruma göre süz">
          <option value="">Tüm durumlar</option>
          {Object.entries(TEMPLATE_STATUS).map(([k, v]) => (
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
      ) : q.data.length === 0 ? (
        <Empty title="Bu durumda şablon yok" />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Şablon</Th>
              <Th>Tür</Th>
              <Th>Kategori</Th>
              <Th>Durum</Th>
              <Th>Güncelleme</Th>
            </tr>
          </thead>
          <tbody>
            {q.data.map((t) => {
              const st = TEMPLATE_STATUS[t.status];
              const body = (t.components.find((c) => c.type === "BODY")?.text as string | undefined) ?? "";
              return (
                <Tr key={t.id} className="hover:bg-paper/70">
                  <Td className="max-w-[420px]">
                    <Link href={`/sablonlar/${t.id}`} className="font-medium hover:text-compass">
                      {t.name}
                    </Link>
                    <div className="truncate text-[12.5px] text-ink-3">{body}</div>
                  </Td>
                  <Td>{KIND[t.kind] ?? t.kind}</Td>
                  <Td>{TEMPLATE_CATEGORY[t.category] ?? t.category}</Td>
                  <Td>
                    <Badge tone={st?.tone}>{st?.label ?? t.status}</Badge>
                  </Td>
                  <Td className="whitespace-nowrap">{fmtDate(t.updated_at)}</Td>
                </Tr>
              );
            })}
          </tbody>
        </Table>
      )}
    </>
  );
}
