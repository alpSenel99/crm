"use client";

import { usePathname, useRouter } from "next/navigation";
import { Suspense, useEffect } from "react";
import { Sidebar } from "@/components/shell/sidebar";
import { Spinner } from "@/components/ui/page";
import { useAuth } from "@/lib/auth";

/** Kendi tam ekran düzenini kuran sayfalar */
const FULL_BLEED = ["/gelen-kutusu", "/akislar/"];

export function PanelShell({ children }: { children: React.ReactNode }) {
  const { me, loading, mfaSetupRequired } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (loading) return;
    if (!me) router.replace(`/giris?next=${encodeURIComponent(pathname)}`);
    else if (mfaSetupRequired && !pathname.startsWith("/hesap")) router.replace("/hesap?kurulum=1");
  }, [loading, me, mfaSetupRequired, pathname, router]);

  if (loading || !me) {
    return (
      <div className="grid min-h-screen place-items-center">
        <Spinner label="Oturum kontrol ediliyor" />
      </div>
    );
  }

  return (
    <div className="min-h-screen">
      <Sidebar />
      <main className="lg:pl-[248px]">
        {FULL_BLEED.some((p) => pathname.startsWith(p)) ? (
          <Suspense fallback={<Spinner />}>{children}</Suspense>
        ) : (
          <div className="mx-auto max-w-[1280px] px-5 py-7 lg:px-9">
            <Suspense fallback={<Spinner />}>{children}</Suspense>
          </div>
        )}
      </main>
    </div>
  );
}
