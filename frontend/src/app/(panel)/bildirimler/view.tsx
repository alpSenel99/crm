"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { ErrorNote, PageHeader, Spinner } from "@/components/ui/page";
import { api, type Schemas, unwrap } from "@/lib/api";
import { cn, fmtAgo } from "@/lib/utils";

type Notification = Schemas["NotificationOut"];

export function NotificationsPage() {
  const qc = useQueryClient();
  const router = useRouter();
  const q = useQuery({
    queryKey: ["notifications"],
    queryFn: () => unwrap(api.GET("/api/v1/notifications", { params: { query: { limit: 100 } } })),
    refetchInterval: 30_000,
  });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["notifications"] });
    qc.invalidateQueries({ queryKey: ["notifications-unread"] });
  };
  const readAll = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/notifications/read-all")),
    onSuccess: refresh,
  });
  const open = async (n: Notification) => {
    if (!n.read_at) {
      await api.POST("/api/v1/notifications/{notification_id}/read", {
        params: { path: { notification_id: n.id } },
      });
      refresh();
    }
    if (n.link) router.push(n.link);
  };
  const unread = q.data?.filter((n) => !n.read_at).length ?? 0;

  return (
    <>
      <PageHeader
        title="Bildirimler"
        description="Size atanan konuşmalar, görevler ve sistem uyarıları."
        actions={
          unread ? (
            <Button variant="secondary" size="sm" disabled={readAll.isPending} onClick={() => readAll.mutate()}>
              Tümünü okundu yap
            </Button>
          ) : null
        }
      />
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : !q.data.length ? (
        <p className="text-[14px] text-ink-3">Henüz bildiriminiz yok.</p>
      ) : (
        <ul className="max-w-[860px] divide-y divide-rule-2 border-y border-ink">
          {q.data.map((n) => (
            <li key={n.id}>
              <button
                type="button"
                onClick={() => open(n)}
                className="flex w-full items-start gap-3 px-1 py-3 text-left hover:bg-paper-2 focus-visible:bg-paper-2"
              >
                <span
                  className={cn("mt-[7px] size-2 shrink-0 rounded-full", n.read_at ? "bg-transparent" : "bg-compass")}
                  aria-label={n.read_at ? undefined : "Okunmadı"}
                />
                <span className="min-w-0 flex-1">
                  <span className={cn("block text-[14.5px] text-ink", !n.read_at && "font-semibold")}>{n.title}</span>
                  {n.body ? <span className="mt-0.5 block text-[13.5px] text-ink-2">{n.body}</span> : null}
                </span>
                <span className="shrink-0 text-[12.5px] text-ink-3">{fmtAgo(n.created_at)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
