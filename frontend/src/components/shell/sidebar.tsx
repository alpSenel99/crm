"use client";

import { useQuery } from "@tanstack/react-query";
import { Bell, LogOut, Menu, UserRound, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { api, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { NAV } from "./nav";

/** Kullanıcının çalıştığı bölge: grafit menünün tepesinde, kırmızı şeridin altında büyük harflerle durur. */
function regionTitle(me: NonNullable<ReturnType<typeof useAuth>["me"]>) {
  if (me.district_name) return { place: me.district_name, scope: `${me.province_name} ilçe teşkilatı` };
  if (me.province_name) return { place: me.province_name, scope: "İl teşkilatı" };
  return { place: "Türkiye", scope: "Genel merkez" };
}

export function Sidebar() {
  const { me, can, logout } = useAuth();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const summary = useQuery({
    queryKey: ["inbox-summary"],
    queryFn: () => unwrap(api.GET("/api/v1/inbox/summary")),
    enabled: can("inbox:read"),
    refetchInterval: 20_000,
  });
  const complaints = useQuery({
    queryKey: ["complaints-summary"],
    queryFn: () => unwrap(api.GET("/api/v1/complaints/summary")),
    enabled: can("complaint:read"),
    refetchInterval: 30_000,
  });
  const unread = useQuery({
    queryKey: ["notifications-unread"],
    queryFn: () => unwrap(api.GET("/api/v1/notifications", { params: { query: { unread: true, limit: 100 } } })),
    enabled: !!me,
    refetchInterval: 30_000,
  });
  if (!me) return null;
  const unreadCount = unread.data?.length ?? 0;
  const region = regionTitle(me);
  const counts: Record<string, number | undefined> = {
    "/gelen-kutusu": can("inbox:assign") ? summary.data?.unassigned : summary.data?.mine,
    "/sikayetler": complaints.data?.needs_review,
  };
  const isActive = (href: string) => (href === "/" ? pathname === "/" : pathname.startsWith(href));

  const body = (
    <div className="flex h-full flex-col">
      <div className="border-t-4 border-b border-t-compass border-b-white/10 px-5 pt-5 pb-5">
        <p className="text-[12.5px] text-white/60">{region.scope}</p>
        <p className="mt-1 font-cond text-[36px] leading-[0.98] font-bold tracking-[-0.045em] break-words text-white">
          {region.place}
        </p>
      </div>
      <nav className="flex-1 overflow-y-auto px-3 py-4" aria-label="Ana menü">
        {NAV.map((group) => {
          const items = group.items.filter((i) => can(i.perm));
          if (!items.length) return null;
          return (
            <div key={group.label} className="mb-5">
              <p className="px-2 pb-1.5 text-[12px] text-white/50">{group.label}</p>
              <ul className="space-y-0.5">
                {items.map((item) => {
                  const active = isActive(item.href);
                  const count = counts[item.href];
                  return (
                    <li key={item.href}>
                      <Link
                        href={item.href}
                        onClick={() => setOpen(false)}
                        aria-current={active ? "page" : undefined}
                        className={cn(
                          "flex items-center gap-2.5 rounded-[10px] px-2.5 py-[7px] text-[14px] text-white/75 hover:bg-white/8 hover:text-white",
                          active && "bg-compass font-semibold text-white hover:bg-compass hover:text-white",
                        )}
                      >
                        <item.icon className={cn("size-4 shrink-0", active ? "text-white" : "text-white/50")} />
                        <span className="flex-1 truncate">{item.label}</span>
                        {count ? (
                          <span className={cn("rounded-full px-1.5 text-[11.5px] leading-[18px] font-semibold", active ? "bg-white text-compass-ink" : "bg-compass text-white")}>
                            {count}
                          </span>
                        ) : null}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </nav>
      <div className="border-t border-white/10 p-3">
        <Link
          href="/bildirimler"
          onClick={() => setOpen(false)}
          aria-current={pathname.startsWith("/bildirimler") ? "page" : undefined}
          className={cn(
            "mb-1 flex items-center gap-2.5 rounded-[10px] px-2.5 py-[7px] text-[14px] text-white/75 hover:bg-white/8 hover:text-white",
            pathname.startsWith("/bildirimler") && "bg-white/12 text-white",
          )}
        >
          <Bell className="size-4 shrink-0 text-white/50" />
          <span className="flex-1">Bildirimler</span>
          {unreadCount ? (
            <span className="rounded-full bg-compass px-1.5 text-[11.5px] leading-[18px] font-semibold text-white">
              {unreadCount >= 100 ? "99+" : unreadCount}
            </span>
          ) : null}
        </Link>
        <Link
          href="/hesap"
          onClick={() => setOpen(false)}
          className={cn(
            "flex items-center gap-2.5 rounded-[10px] px-2 py-2 hover:bg-white/8",
            pathname.startsWith("/hesap") && "bg-white/12",
          )}
        >
          <span className="grid size-8 shrink-0 place-items-center rounded-full bg-white/12 text-white/80">
            <UserRound className="size-4" />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13.5px] font-semibold text-white">{me.full_name}</span>
            <span className="block truncate text-[12px] text-white/55">{me.role_label}</span>
          </span>
        </Link>
        <button
          type="button"
          onClick={logout}
          className="mt-1 flex w-full items-center gap-2.5 rounded-[10px] px-2 py-2 text-[13.5px] text-white/60 hover:bg-white/8 hover:text-white"
        >
          <LogOut className="size-4" /> Çıkış yap
        </button>
      </div>
    </div>
  );

  return (
    <>
      <div className="sticky top-0 z-30 flex items-center justify-between border-t-4 border-t-compass bg-ink px-4 py-2.5 lg:hidden">
        <span className="font-cond text-lg font-bold text-white">{region.place}</span>
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="rounded-[10px] p-1.5 text-white/80 hover:bg-white/10"
          aria-label="Menüyü aç"
        >
          <Menu className="size-5" />
        </button>
      </div>
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-[248px] bg-ink lg:block">{body}</aside>
      {open ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button type="button" className="absolute inset-0 bg-ink/40" onClick={() => setOpen(false)} aria-label="Menüyü kapat" />
          <aside className="absolute inset-y-0 left-0 w-[272px] bg-ink">
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="absolute top-3 right-3 rounded-[10px] p-1.5 text-white/70 hover:bg-white/10"
              aria-label="Menüyü kapat"
            >
              <X className="size-5" />
            </button>
            {body}
          </aside>
        </div>
      ) : null}
    </>
  );
}
