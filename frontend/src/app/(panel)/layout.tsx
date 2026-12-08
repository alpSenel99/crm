import { Suspense } from "react";
import { PanelShell } from "@/components/shell/panel-shell";
import { Spinner } from "@/components/ui/page";

// Panel oturuma bağlı ve istemcide çizilir; anlık gezinme doğrulaması bu bölüm için kapalı.
export const instant = false;

// Panel tamamen istemci tarafında, oturuma göre çizilir; URL'ye bağlı kabuk Suspense içinde akar.
export default function PanelLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="grid min-h-screen place-items-center">
          <Spinner label="Panel yükleniyor" />
        </div>
      }
    >
      <PanelShell>{children}</PanelShell>
    </Suspense>
  );
}
