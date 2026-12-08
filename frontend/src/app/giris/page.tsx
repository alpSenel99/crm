import { Suspense } from "react";
import { LoginForm } from "./login-form";

export const metadata = { title: "Giriş" };

export default function LoginPage() {
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div className="hidden flex-col justify-between bg-ink p-10 text-white lg:flex">
        <p className="font-cond text-xl font-semibold">Teşkilat CRM</p>
        <div className="max-w-[34ch]">
          <p className="font-cond text-[44px] leading-[1.05] font-semibold">
            Üyeyle konuşmanın kaydı, rızasıyla birlikte tutulur.
          </p>
          <p className="mt-4 text-[15px] leading-relaxed text-white/65">
            Mesajlar resmî WhatsApp Business altyapısıyla gider. Rıza vermeyen kişiye hiçbir kampanya ulaşmaz.
          </p>
        </div>
        <p className="text-[13px] text-white/45">Erişimler denetim kaydına işlenir.</p>
      </div>
      <div className="flex items-center justify-center px-6 py-12">
        <Suspense>
          <LoginForm />
        </Suspense>
      </div>
    </div>
  );
}
