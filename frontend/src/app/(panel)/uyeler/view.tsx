"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Plus, SlidersHorizontal } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useDeferredValue, useState } from "react";
import { toast } from "sonner";
import { activeFilterCount, cleanFilter, type MemberFilter, MemberFilterForm } from "@/components/members/filter-form";
import { MemberForm, toCreateBody } from "@/components/members/member-form";
import { ConsentMark } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Input } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Pager, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { api, download, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { toQuery } from "@/lib/query";
import { cn, fmtAgo, fmtNum, fmtPhone } from "@/lib/utils";

const SIZE = 50;

export function MembersPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const router = useRouter();
  const [filter, setFilter] = useState<MemberFilter>({});
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState<"name" | "-created" | "-last_inbound">("name");
  const [showFilters, setShowFilters] = useState(false);
  const [adding, setAdding] = useState(false);
  const deferred = useDeferredValue(filter);
  const clean = cleanFilter(deferred);

  const q = useQuery({
    queryKey: ["members", clean, page, sort],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/members", {
          params: { query: { ...clean, sort, limit: SIZE, offset: (page - 1) * SIZE } },
        }),
      ),
    placeholderData: keepPreviousData,
  });

  const create = useMutation({
    mutationFn: (body: ReturnType<typeof toCreateBody>) => unwrap(api.POST("/api/v1/members", { body })),
    onSuccess: (m) => {
      toast.success("Üye eklendi");
      qc.invalidateQueries({ queryKey: ["members"] });
      setAdding(false);
      router.push(`/uyeler/${m.id}`);
    },
  });

  const changeFilter = (f: MemberFilter) => {
    setFilter(f);
    setPage(1);
  };
  const count = activeFilterCount(filter);

  async function exportAs(format: "csv" | "xlsx") {
    try {
      await download(`/api/v1/members/export?${toQuery({ ...cleanFilter(filter), format })}`, `uyeler.${format}`);
      toast.success("Dışa aktarma indirildi. İşlem denetim kaydına yazıldı.");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Dışa aktarılamadı");
    }
  }

  return (
    <>
      <PageHeader
        title="Üyeler"
        description="Yetki alanınızdaki üyeler. Bir üyenin kaydını açmak denetim kaydına işlenir."
        actions={
          <>
            {can("member:export") ? (
              <>
                <Button size="sm" onClick={() => exportAs("csv")}>
                  <Download /> CSV
                </Button>
                <Button size="sm" onClick={() => exportAs("xlsx")}>
                  <Download /> Excel
                </Button>
              </>
            ) : null}
            {can("member:write") ? (
              <Button size="sm" variant="primary" onClick={() => setAdding(true)}>
                <Plus /> Üye ekle
              </Button>
            ) : null}
          </>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Input
          value={filter.q ?? ""}
          onChange={(e) => changeFilter({ ...filter, q: e.target.value || null })}
          placeholder="Ad veya telefonla ara"
          className="max-w-xs"
          aria-label="Ad veya telefonla ara"
        />
        <Button size="md" onClick={() => setShowFilters((v) => !v)} aria-expanded={showFilters}>
          <SlidersHorizontal /> Filtreler{count ? ` (${count})` : ""}
        </Button>
        {count ? (
          <Button variant="ghost" onClick={() => changeFilter({ q: filter.q })}>
            Filtreleri temizle
          </Button>
        ) : null}
        <label className="ml-auto flex items-center gap-2 text-[13px] text-ink-2">
          Sırala
          <select
            value={sort}
            onChange={(e) => setSort(e.target.value as typeof sort)}
            className="h-8 rounded-[6px] border border-rule bg-surface px-2 text-[13px] text-ink"
          >
            <option value="name">Ada göre</option>
            <option value="-created">En yeni kayıt</option>
            <option value="-last_inbound">Son mesaj atan</option>
          </select>
        </label>
      </div>

      <div className={cn("grid gap-5", showFilters && "lg:grid-cols-[300px_minmax(0,1fr)]")}>
        {showFilters ? (
          <aside className="self-start rounded-[10px] border border-rule bg-surface p-4 lg:sticky lg:top-6">
            <MemberFilterForm value={filter} onChange={changeFilter} showSearch={false} compact />
          </aside>
        ) : null}
        <div className="min-w-0">
          {q.isPending ? (
            <Spinner />
          ) : q.error ? (
            <ErrorNote error={q.error} />
          ) : q.data.items.length === 0 ? (
            <Empty
              title={count || filter.q ? "Bu filtrelere uyan üye yok" : "Henüz üye yok"}
              action={
                can("member:import") && !count && !filter.q ? (
                  <Button asChild variant="primary">
                    <Link href="/ice-aktarma">Dosyadan üye aktar</Link>
                  </Button>
                ) : undefined
              }
            >
              {count || filter.q ? "Filtreleri gevşetmeyi deneyin." : "Üyeleri tek tek ekleyebilir ya da CSV veya Excel dosyasından aktarabilirsiniz."}
            </Empty>
          ) : (
            <>
              <Table className={cn(q.isPlaceholderData && "opacity-60")}>
                <thead>
                  <tr>
                    <Th>Ad soyad</Th>
                    <Th>Telefon</Th>
                    <Th>Bölge</Th>
                    <Th className="hidden xl:table-cell">Etiketler</Th>
                    <Th>Rıza</Th>
                    <Th className="text-right">Son mesajı</Th>
                  </tr>
                </thead>
                <tbody>
                  {q.data.items.map((m) => (
                    <Tr key={m.id} className="hover:bg-paper/70">
                      <Td className="min-w-[180px]">
                        <Link href={`/uyeler/${m.id}`} className="font-medium hover:text-compass">
                          {m.full_name}
                        </Link>
                        {m.role_title ? <div className="text-[12.5px] text-ink-3">{m.role_title}</div> : null}
                      </Td>
                      <Td className="whitespace-nowrap">{fmtPhone(m.phone)}</Td>
                      <Td className="min-w-[150px]">
                        {m.district_name ?? "–"}
                        {m.province_name ? <span className="text-ink-3">, {m.province_name}</span> : null}
                      </Td>
                      <Td className="hidden xl:table-cell">
                        <div className="flex max-w-[240px] flex-wrap gap-1">
                          {m.tags.slice(0, 3).map((t) => (
                            <span key={t} className="rounded-[4px] bg-rule-2 px-1.5 text-[12px] leading-5 text-ink-2">
                              {t}
                            </span>
                          ))}
                          {m.tags.length > 3 ? <span className="text-[12px] text-ink-3">+{m.tags.length - 3}</span> : null}
                        </div>
                      </Td>
                      <Td>
                        <ConsentMark optIn={m.opt_in_status} />
                      </Td>
                      <Td className="text-right whitespace-nowrap text-ink-2">{fmtAgo(m.last_inbound_at) || "–"}</Td>
                    </Tr>
                  ))}
                </tbody>
              </Table>
              <Pager page={page} size={SIZE} total={q.data.total} onPage={setPage} />
            </>
          )}
          {q.data ? (
            <p className="sr-only" aria-live="polite">
              {fmtNum(q.data.total)} üye bulundu
            </p>
          ) : null}
        </div>
      </div>

      <Dialog open={adding} onOpenChange={setAdding}>
        <DialogContent title="Üye ekle" className="w-[min(640px,calc(100vw-2rem))]">
          <MemberForm
            busy={create.isPending}
            error={create.error}
            onCancel={() => setAdding(false)}
            onSubmit={(v) => create.mutate(toCreateBody(v))}
          />
        </DialogContent>
      </Dialog>
    </>
  );
}
