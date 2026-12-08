"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { firstAllowed } from "@/components/shell/nav";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { ErrorNote } from "@/components/ui/page";
import { useAuth } from "@/lib/auth";

export function LoginForm() {
  const { me, loading, login, loginMfa, can } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (loading || !me) return;
    const next = params.get("next");
    router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : firstAllowed(can));
  }, [loading, me, params, router, can]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mfaToken) {
        await loginMfa(mfaToken, code.replace(/\s/g, ""));
      } else {
        const res = await login(email.trim(), password);
        if (res.status === "mfa_required") setMfaToken(res.mfaToken);
        if (res.status === "mfa_setup_required") router.replace("/hesap?kurulum=1");
      }
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="w-full max-w-[360px]" noValidate>
      <h1 className="font-cond text-[28px] font-semibold">{mfaToken ? "Doğrulama kodu" : "Panele giriş"}</h1>
      <p className="mt-1 mb-6 text-sm text-ink-2">
        {mfaToken
          ? "Doğrulama uygulamanızdaki 6 haneli kodu girin."
          : "Size tanımlanan e-posta adresi ve parolayla giriş yapın."}
      </p>
      <div className="space-y-4">
        {mfaToken ? (
          <Field label="Kod" htmlFor="code">
            <Input
              id="code"
              inputMode="numeric"
              autoComplete="one-time-code"
              autoFocus
              maxLength={7}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              className="h-11 text-center text-lg tracking-[0.3em]"
            />
          </Field>
        ) : (
          <>
            <Field label="E-posta" htmlFor="email">
              <Input
                id="email"
                type="email"
                autoComplete="username"
                autoFocus
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </Field>
            <Field label="Parola" htmlFor="password">
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
          </>
        )}
        {error ? <ErrorNote error={error} /> : null}
        <Button
          type="submit"
          variant="primary"
          className="h-10 w-full"
          disabled={busy || (mfaToken ? code.trim().length < 6 : !email || !password)}
        >
          {busy ? "Kontrol ediliyor" : mfaToken ? "Doğrula" : "Giriş yap"}
        </Button>
        {mfaToken ? (
          <Button
            variant="link"
            className="w-full"
            onClick={() => {
              setMfaToken(null);
              setCode("");
              setError(null);
            }}
          >
            Farklı hesapla giriş yap
          </Button>
        ) : null}
      </div>
    </form>
  );
}
