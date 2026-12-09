import { Suspense } from "react";
import { LoginForm } from "./login-form";

export const metadata = { title: "Giriş" };

export default function LoginPage() {
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div className="hidden flex-col justify-between bg-compass p-10 text-white lg:flex">
        <p className="font-cond text-xl font-bold text-white">Teşkilat CRM</p>
        <div className="max-w-[520px] border-t-2 border-white pt-6">
          <p className="font-cond text-[48px] leading-[1.0] font-bold tracking-[-0.045em] text-white">
            Üyeyle konuşmanın kaydı, rızasıyla birlikte tutulur.
          </p>
          <p className="mt-5 max-w-[46ch] text-[15.5px] leading-relaxed text-white/85">
            Mesajlar resmî WhatsApp Business altyapısıyla gider. Rıza vermeyen kişiye hiçbir kampanya ulaşmaz.
          </p>
        </div>
        <p className="text-[13px] text-white/70">Erişimler denetim kaydına işlenir.</p>
      </div>
      <div className="flex items-center justify-center px-6 py-12">
        <Suspense>
          <LoginForm />
        </Suspense>
      </div>
    </div>
  );
}
