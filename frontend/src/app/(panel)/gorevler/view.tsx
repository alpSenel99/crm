"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquare } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox, Select } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Pager, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useDistricts, useProvinces } from "@/lib/hooks";
import { TASK_STATUS, VOLUNTEER_STATUS } from "@/lib/labels";
import { fmtAgo, fmtDateTime } from "@/lib/utils";

const SIZE = 25;

export function TasksPage() {
  const { can } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const tab = params.get("sekme") === "basvurular" && can("member:read") ? "basvurular" : "gorevler";
  return (
    <>
      <PageHeader
        title="Görevler ve başvurular"
        description="Akışların ve ekibin açtığı takip işleri. Bölgenizdeki kayıtları görürsünüz; bir işi üstlenip durumunu güncelleyerek ekibe haber verin."
      />
      <Tabs value={tab} onValueChange={(v) => router.replace(v === "basvurular" ? `${pathname}?sekme=basvurular` : pathname, { scroll: false })}>
        <TabsList className="mb-4">
          <TabsTrigger value="gorevler">Görevler</TabsTrigger>
          {can("member:read") ? <TabsTrigger value="basvurular">Gönüllü başvuruları</TabsTrigger> : null}
        </TabsList>
        <TabsContent value="gorevler">
          <TaskList />
        </TabsContent>
        <TabsContent value="basvurular">
          <ApplicationList />
        </TabsContent>
      </Tabs>
    </>
  );
}

function DistrictName({ provinceId, districtId }: { provinceId: number | null; districtId: number | null }) {
  const d = useDistricts(provinceId);
  const provinces = useProvinces();
  const dn = d.data?.find((x) => x.id === districtId)?.name;
  return (
    <span className="whitespace-nowrap">
      {provinces.data?.find((x) => x.id === provinceId)?.name ?? "—"}
      {dn ? ` / ${dn}` : ""}
    </span>
  );
}

function TaskList() {
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<"" | "OPEN" | "IN_PROGRESS" | "DONE">("OPEN");
  const [mine, setMine] = useState(false);
  const q = useQuery({
    queryKey: ["tasks", status, mine, page],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/tasks", {
          params: { query: { status: status || undefined, mine, limit: SIZE, offset: (page - 1) * SIZE } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Schemas["TaskUpdate"] }) =>
      unwrap(api.PATCH("/api/v1/tasks/{task_id}", { params: { path: { task_id: id } }, body })),
    onSuccess: () => {
      toast.success("Görev güncellendi");
      qc.invalidateQueries({ queryKey: ["tasks"] });
    },
    onError: (e) => toast.error(e.message),
  });
  const canAssign = can("inbox:assign");

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-4">
        <Select
          className="w-48"
          aria-label="Durum"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value as typeof status);
            setPage(1);
          }}
        >
          <option value="">Tüm durumlar</option>
          {Object.entries(TASK_STATUS).map(([k, v]) => (
            <option key={k} value={k}>
              {v.label}
            </option>
          ))}
        </Select>
        <Checkbox
          label="Yalnızca bana atananlar"
          checked={mine}
          onChange={(e) => {
            setMine(e.target.checked);
            setPage(1);
          }}
        />
      </div>
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : q.data.items.length === 0 ? (
        <Empty title={status === "OPEN" ? "Açık görev yok" : "Görev bulunamadı"}>
          Akışlar yöneticiye bildirim gönderdiğinde ya da bir sohbet temsilciye devredildiğinde burada görev açılır.
        </Empty>
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>Görev</Th>
                <Th>Üye</Th>
                <Th>Bölge</Th>
                <Th>Üstlenen</Th>
                <Th>Durum</Th>
              </tr>
            </thead>
            <tbody>
              {q.data.items.map((t) => (
                <Tr key={t.id}>
                  <Td className="max-w-[340px]">
                    <div className="font-medium">{t.title}</div>
                    {t.description ? <p className="line-clamp-2 text-[13px] text-ink-2">{t.description}</p> : null}
                    <div className="mt-0.5 text-[12px] text-ink-3" title={fmtDateTime(t.created_at)}>
                      {fmtAgo(t.created_at)}
                    </div>
                  </Td>
                  <Td>
                    {t.member_id ? (
                      <div className="flex items-center gap-2">
                        <Link href={`/uyeler/${t.member_id}`} className="hover:text-compass">
                          {t.member_name ?? "Üye kaydı"}
                        </Link>
                        {t.conversation_id ? (
                          <Link
                            href={`/gelen-kutusu?k=${t.conversation_id}`}
                            className="text-ink-3 hover:text-compass"
                            aria-label="Sohbeti aç"
                            title="Sohbeti aç"
                          >
                            <MessageSquare className="size-3.5" />
                          </Link>
                        ) : null}
                      </div>
                    ) : (
                      "—"
                    )}
                  </Td>
                  <Td className="text-[13px] text-ink-2">
                    <DistrictName provinceId={t.province_id} districtId={t.district_id} />
                  </Td>
                  <Td className="text-[13px]">
                    {t.assignee_name ?? <span className="text-ink-3">Kimse</span>}
                    {canAssign && t.assigned_user_id !== me?.id && t.status !== "DONE" ? (
                      <Button
                        size="sm"
                        variant="link"
                        className="ml-1"
                        onClick={() => update.mutate({ id: t.id, body: { assigned_user_id: me?.id, status: "IN_PROGRESS" } })}
                      >
                        Üstlen
                      </Button>
                    ) : null}
                  </Td>
                  <Td>
                    <Select
                      aria-label="Görev durumu"
                      className="h-8 w-32 text-[13px]"
                      value={t.status}
                      disabled={update.isPending}
                      onChange={(e) => update.mutate({ id: t.id, body: { status: e.target.value as Schemas["TaskStatus"] } })}
                    >
                      {Object.entries(TASK_STATUS).map(([k, v]) => (
                        <option key={k} value={k}>
                          {v.label}
                        </option>
                      ))}
                    </Select>
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>
          <Pager page={page} size={SIZE} total={q.data.total} onPage={setPage} />
        </>
      )}
    </>
  );
}

function ApplicationList() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("NEW");
  const q = useQuery({
    queryKey: ["volunteer-applications", status, page],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/volunteer-applications", {
          params: { query: { status: status || undefined, limit: SIZE, offset: (page - 1) * SIZE } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
  const update = useMutation({
    mutationFn: ({ id, status }: { id: string; status: Schemas["VolunteerApplicationStatus"] }) =>
      unwrap(api.PATCH("/api/v1/volunteer-applications/{app_id}", { params: { path: { app_id: id } }, body: { status } })),
    onSuccess: () => {
      toast.success("Başvuru güncellendi");
      qc.invalidateQueries({ queryKey: ["volunteer-applications"] });
    },
    onError: (e) => toast.error(e.message),
  });
  const write = can("member:write");

  return (
    <>
      <div className="mb-3">
        <Select
          className="w-48"
          aria-label="Başvuru durumu"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            setPage(1);
          }}
        >
          <option value="">Tüm durumlar</option>
          {Object.entries(VOLUNTEER_STATUS).map(([k, v]) => (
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
        <Empty title="Başvuru yok">Gönüllü akışını tamamlayan üyelerin başvuruları burada listelenir.</Empty>
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>Üye</Th>
                <Th>Bölge</Th>
                <Th>İlgi alanı</Th>
                <Th>İstediği görev</Th>
                <Th>Başvuru</Th>
                <Th>Durum</Th>
              </tr>
            </thead>
            <tbody>
              {q.data.items.map((a) => (
                <Tr key={a.id}>
                  <Td>
                    <Link href={`/uyeler/${a.member_id}`} className="font-medium hover:text-compass">
                      {a.member_name ?? "Üye kaydı"}
                    </Link>
                  </Td>
                  <Td className="text-[13px] text-ink-2">
                    <DistrictName provinceId={a.province_id} districtId={a.district_id} />
                  </Td>
                  <Td>{a.interest ?? "—"}</Td>
                  <Td>{a.requested_task ?? "—"}</Td>
                  <Td className="whitespace-nowrap text-[13px] text-ink-2">{fmtAgo(a.created_at)}</Td>
                  <Td>
                    {write ? (
                      <Select
                        aria-label="Başvuru durumu"
                        className="h-8 w-36 text-[13px]"
                        value={a.status}
                        disabled={update.isPending}
                        onChange={(e) =>
                          update.mutate({ id: a.id, status: e.target.value as Schemas["VolunteerApplicationStatus"] })
                        }
                      >
                        {Object.entries(VOLUNTEER_STATUS).map(([k, v]) => (
                          <option key={k} value={k}>
                            {v.label}
                          </option>
                        ))}
                      </Select>
                    ) : (
                      <Badge tone={VOLUNTEER_STATUS[a.status]?.tone}>{VOLUNTEER_STATUS[a.status]?.label ?? a.status}</Badge>
                    )}
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>
          <Pager page={page} size={SIZE} total={q.data.total} onPage={setPage} />
        </>
      )}
    </>
  );
}
