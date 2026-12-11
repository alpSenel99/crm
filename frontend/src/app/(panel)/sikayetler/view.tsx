"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Badge } from "@/components/ui/badge";
import { Field, Select } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Pager, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { COMPLAINT_STATUS, URGENCY_LABEL } from "@/lib/labels";
import { cn, fmtDateTime } from "@/lib/utils";

const SIZE = 30;
type Status = Schemas["ComplaintStatus"];

export function ComplaintsPage() {
  const { can } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const review = params.get("sekme") === "inceleme";
  const status = (params.get("durum") as Status | null) ?? undefined;
  const category = params.get("kategori") ?? undefined;
  const page = Math.max(1, Number(params.get("sayfa") ?? 1) || 1);

  const setParam = (changes: Record<string, string | null>) => {
    const sp = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(changes)) {
      if (v) sp.set(k, v);
      else sp.delete(k);
    }
    if (!("sayfa" in changes)) sp.delete("sayfa");
    const qs = sp.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };

  const categories = useQuery({
    queryKey: ["authority-categories"],
    queryFn: () => unwrap(api.GET("/api/v1/authorities/categories")),
    enabled: can("authority:manage"),
    staleTime: Infinity,
  });
  const list = useQuery({
    queryKey: ["complaints", { review, status, category, page }],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/complaints", {
          params: { query: { needs_review: review ? true : undefined, status, category, page, page_size: SIZE } },
        }),
      ),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  });

  return (
    <>
      <PageHeader
        title="Şikâyetler"
        description="Vatandaşların WhatsApp'tan ilettiği şikâyetler. Yapay zekânın emin olamadığı ya da hassas bulduğu kayıtlar inceleme bekler."
      />
      <Tabs value={review ? "inceleme" : "tumu"} onValueChange={(v) => setParam({ sekme: v === "inceleme" ? "inceleme" : null })}>
        <TabsList className="mb-4">
          <TabsTrigger value="tumu">Tümü</TabsTrigger>
          <TabsTrigger value="inceleme">İnceleme bekleyenler</TabsTrigger>
        </TabsList>
      </Tabs>
      <div className="mb-4 flex flex-wrap gap-3">
        <Field label="Durum" htmlFor="s-status" className="w-48">
          <Select id="s-status" value={status ?? ""} onChange={(e) => setParam({ durum: e.target.value || null })}>
            <option value="">Tümü</option>
            {Object.entries(COMPLAINT_STATUS).map(([k, v]) => (
              <option key={k} value={k}>
                {v.label}
              </option>
            ))}
          </Select>
        </Field>
        {categories.data ? (
          <Field label="Kategori" htmlFor="s-category" className="w-56">
            <Select id="s-category" value={category ?? ""} onChange={(e) => setParam({ kategori: e.target.value || null })}>
              <option value="">Tümü</option>
              {categories.data.categories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </Select>
          </Field>
        ) : null}
      </div>
      {list.isPending ? (
        <Spinner />
      ) : list.error ? (
        <ErrorNote error={list.error} />
      ) : list.data.items.length === 0 ? (
        <Empty title={review ? "İnceleme bekleyen şikâyet yok" : "Şikâyet bulunamadı"} />
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>Tarih</Th>
                <Th>Mahalle</Th>
                <Th>Kategori</Th>
                <Th>Özet</Th>
                <Th>Durum</Th>
                <Th>Aciliyet</Th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((c) => {
                const st = COMPLAINT_STATUS[c.status];
                return (
                  <Tr key={c.id} className="cursor-pointer hover:bg-paper/70" onClick={() => router.push(`/sikayetler/${c.id}`)}>
                    <Td className="whitespace-nowrap text-[13px] text-ink-2">{fmtDateTime(c.created_at)}</Td>
                    <Td className="text-[13px]">{c.neighborhood ?? "–"}</Td>
                    <Td className="text-[13px]">{c.category ?? "–"}</Td>
                    <Td>
                      <Link href={`/sikayetler/${c.id}`} onClick={(e) => e.stopPropagation()} className="line-clamp-2 max-w-[48ch] text-[13.5px] hover:underline">
                        {c.summary}
                      </Link>
                      {c.needs_review ? <p className="mt-0.5 text-[12px] text-ink-3">İnceleme bekliyor{c.review_reason ? `: ${c.review_reason}` : ""}</p> : null}
                    </Td>
                    <Td>
                      <Badge tone={st?.tone}>{st?.label ?? c.status}</Badge>
                    </Td>
                    <Td className={cn("text-[13px]", c.urgency === "HIGH" && "font-semibold text-compass-ink")}>{URGENCY_LABEL[c.urgency]}</Td>
                  </Tr>
                );
              })}
            </tbody>
          </Table>
          <Pager page={page} size={SIZE} total={list.data.total} onPage={(p) => setParam({ sayfa: p > 1 ? String(p) : null })} />
        </>
      )}
    </>
  );
}
