"use client";

import { useMutation } from "@tanstack/react-query";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";
import { toast } from "sonner";
import { firstAllowed } from "@/components/shell/nav";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { ErrorNote, PageHeader, Section } from "@/components/ui/page";
import { api, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function AccountPage() {
  const { me, mfaSetupRequired } = useAuth();
  const params = useSearchParams();
  const setup = params.get("kurulum") === "1" || mfaSetupRequired;
  if (!me) return null;
  const region =
    [me.province_name, me.district_name].filter(Boolean).join(" / ") ||
    "Tüm Türkiye";
  return (
    <>
      <PageHeader
        title="Hesabım"
        description="Oturum bilgileriniz ve giriş güvenliğiniz."
      />
      {setup && !me.totp_enabled ? (
        <div className="mb-6 flex gap-3 rounded-[12px] border border-warn/40 bg-warn-wash px-4 py-3 text-sm text-ink">
          <ShieldAlert className="mt-0.5 size-5 shrink-0 text-warn" />
          <div>
            <p className="font-medium">
              Devam etmeden önce iki adımlı doğrulamayı kurun
            </p>
            <p className="text-ink-2">
              Yönetici hesapları üye kişisel verilerine eriştiği için girişte
              telefonunuzdaki doğrulama uygulamasından bir kod da istenir.
            </p>
          </div>
        </div>
      ) : null}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <div className="flex flex-col gap-6">
          <Section title="Bilgiler">
            <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2.5 text-sm">
              <dt className="text-ink-3">Ad soyad</dt>
              <dd>{me.full_name}</dd>
              <dt className="text-ink-3">E-posta</dt>
              <dd>{me.email}</dd>
              <dt className="text-ink-3">Rol</dt>
              <dd>{me.role_label}</dd>
              <dt className="text-ink-3">Yetki bölgesi</dt>
              <dd>{region}</dd>
            </dl>
            <p className="mt-4 text-[13px] text-ink-3">
              Ad, rol ya da bölge değişikliği için bağlı olduğunuz yöneticiye
              başvurun.
            </p>
          </Section>
          <Section title="Parola">
            <ChangePassword />
          </Section>
        </div>
        <Section title="İki adımlı doğrulama">
          {me.totp_enabled ? <Disable /> : <Enable />}
        </Section>
      </div>
    </>
  );
}

function Enable() {
  const { me, reloadMe } = useAuth();
  const router = useRouter();
  const [code, setCode] = useState("");
  const start = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/auth/2fa/setup")),
  });
  const verify = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/auth/2fa/verify", { body: { code } })),
    onSuccess: async () => {
      toast.success("İki adımlı doğrulama açıldı");
      await reloadMe();
      router.replace(
        me ? firstAllowed((p) => me.permissions.includes(p)) : "/",
      );
    },
  });

  if (!start.data)
    return (
      <div className="flex flex-col items-start gap-3 text-sm">
        <p className="text-ink-2">
          Google Authenticator, Microsoft Authenticator ya da benzeri bir
          uygulama gerekir. Kurulum iki dakika sürer.
        </p>
        {start.error ? <ErrorNote error={start.error} /> : null}
        <Button
          variant="primary"
          disabled={start.isPending}
          onClick={() => start.mutate()}
        >
          Kurulumu başlat
        </Button>
      </div>
    );

  return (
    <form
      className="flex flex-col gap-4 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        verify.mutate();
      }}
    >
      <ol className="list-decimal space-y-1 pl-5 text-ink-2">
        <li>
          Doğrulama uygulamasında yeni hesap ekleyin ve aşağıdaki kodu okutun.
        </li>
        <li>Uygulamanın gösterdiği 6 haneli kodu yazın.</li>
      </ol>
      <div className="flex flex-wrap items-center gap-5">
        <div className="rounded-[12px] border border-rule bg-white p-3">
          <QRCodeSVG value={start.data.otpauth_uri} size={168} level="M" />
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-[12.5px] text-ink-3">
            Kodu okutamıyorsanız bu anahtarı elle girin:
          </p>
          <code className="mt-1 block break-all rounded-[10px] bg-paper px-2 py-1.5 font-mono text-[13px] tracking-wider">
            {start.data.secret}
          </code>
        </div>
      </div>
      <Field label="Doğrulama kodu" htmlFor="totp-code">
        <Input
          id="totp-code"
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="[0-9]{6}"
          maxLength={6}
          className="w-40 font-mono tracking-[0.3em]"
          value={code}
          onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
          required
        />
      </Field>
      {verify.error ? <ErrorNote error={verify.error} /> : null}
      <Button
        type="submit"
        variant="primary"
        className="self-start"
        disabled={code.length !== 6 || verify.isPending}
      >
        Doğrula ve aç
      </Button>
    </form>
  );
}

function Disable() {
  const { me, reloadMe } = useAuth();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const off = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/auth/2fa/disable", { body: { password, code } }),
      ),
    onSuccess: async () => {
      toast.success("İki adımlı doğrulama kapatıldı");
      setOpen(false);
      await reloadMe();
    },
  });
  const isAdmin = me?.role !== "VOLUNTEER";
  return (
    <div className="flex flex-col gap-3 text-sm">
      <p className="flex items-center gap-2 text-consent">
        <ShieldCheck className="size-4" /> Açık. Girişte doğrulama
        uygulamanızdaki kod istenir.
      </p>
      {isAdmin ? (
        <p className="text-ink-3">
          Yönetici hesaplarında kapatılırsa bir sonraki girişte yeniden kurmanız
          istenir.
        </p>
      ) : null}
      {!open ? (
        <Button
          variant="danger-outline"
          className="self-start"
          onClick={() => setOpen(true)}
        >
          Kapat
        </Button>
      ) : (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            off.mutate();
          }}
        >
          <Field label="Parolanız" htmlFor="d-pass">
            <Input
              id="d-pass"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </Field>
          <Field label="Doğrulama kodu" htmlFor="d-code">
            <Input
              id="d-code"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              className="w-40 font-mono tracking-[0.3em]"
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
              required
            />
          </Field>
          {off.error ? <ErrorNote error={off.error} /> : null}
          <div className="flex gap-2">
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Vazgeç
            </Button>
            <Button
              type="submit"
              variant="danger"
              disabled={off.isPending || code.length !== 6 || !password}
            >
              Doğrulamayı kapat
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}

function ChangePassword() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const mismatch = again.length > 0 && next !== again;
  const change = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/auth/password", {
          body: { current_password: current, new_password: next },
        }),
      ),
    onSuccess: () => {
      toast.success(
        "Parola değiştirildi; diğer cihazlardaki oturumlar kapatıldı",
      );
      setCurrent("");
      setNext("");
      setAgain("");
    },
  });
  return (
    <form
      className="flex flex-col gap-3 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        if (!mismatch) change.mutate();
      }}
    >
      <Field label="Mevcut parola" htmlFor="p-current">
        <Input
          id="p-current"
          type="password"
          autoComplete="current-password"
          value={current}
          onChange={(e) => setCurrent(e.target.value)}
          required
        />
      </Field>
      <Field
        label="Yeni parola"
        htmlFor="p-new"
        hint="En az 10 karakter; harfle birlikte rakam ya da sembol içersin"
      >
        <Input
          id="p-new"
          type="password"
          autoComplete="new-password"
          minLength={10}
          value={next}
          onChange={(e) => setNext(e.target.value)}
          required
        />
      </Field>
      <Field
        label="Yeni parola (tekrar)"
        htmlFor="p-again"
        error={mismatch ? "Parolalar aynı değil." : undefined}
      >
        <Input
          id="p-again"
          type="password"
          autoComplete="new-password"
          value={again}
          onChange={(e) => setAgain(e.target.value)}
          required
        />
      </Field>
      {change.error ? <ErrorNote error={change.error} /> : null}
      <Button
        type="submit"
        variant="primary"
        className="self-start"
        disabled={change.isPending || mismatch || !current || !next}
      >
        Parolayı değiştir
      </Button>
    </form>
  );
}
