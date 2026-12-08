"use client";

import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, refreshAccessToken, type Schemas, setAccessToken, unwrap } from "./api";

export type Me = Schemas["MeResponse"];

export type LoginResult =
  | { status: "ok" }
  | { status: "mfa_required"; mfaToken: string }
  | { status: "mfa_setup_required" };

type AuthState = {
  me: Me | null;
  loading: boolean;
  mfaSetupRequired: boolean;
  can: (perm: string) => boolean;
  login: (email: string, password: string) => Promise<LoginResult>;
  loginMfa: (mfaToken: string, code: string) => Promise<void>;
  logout: () => Promise<void>;
  reloadMe: () => Promise<void>;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const qc = useQueryClient();
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [mfaSetupRequired, setMfaSetupRequired] = useState(false);

  const reloadMe = useCallback(async () => {
    const data = await unwrap(api.GET("/api/v1/auth/me"));
    setMe(data);
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const token = await refreshAccessToken();
      if (token && !cancelled) {
        try {
          await reloadMe();
        } catch {
          setAccessToken(null);
        }
      }
      if (!cancelled) setLoading(false);
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadMe]);

  const login = useCallback(
    async (email: string, password: string): Promise<LoginResult> => {
      const data = await unwrap(api.POST("/api/v1/auth/login", { body: { email, password } }));
      if (data.status === "mfa_required") return { status: "mfa_required", mfaToken: data.mfa_token };
      setAccessToken(data.access_token);
      setMfaSetupRequired(data.status === "mfa_setup_required");
      await reloadMe();
      return { status: data.status };
    },
    [reloadMe],
  );

  const loginMfa = useCallback(
    async (mfaToken: string, code: string) => {
      const data = await unwrap(api.POST("/api/v1/auth/login/mfa", { body: { mfa_token: mfaToken, code } }));
      setAccessToken(data.access_token);
      await reloadMe();
    },
    [reloadMe],
  );

  const logout = useCallback(async () => {
    await api.POST("/api/v1/auth/logout").catch(() => undefined);
    setAccessToken(null);
    setMe(null);
    setMfaSetupRequired(false);
    qc.clear();
  }, [qc]);

  const value = useMemo<AuthState>(
    () => ({
      me,
      loading,
      mfaSetupRequired: mfaSetupRequired && !me?.totp_enabled,
      can: (perm) => !!me?.permissions.includes(perm),
      login,
      loginMfa,
      logout,
      reloadMe,
    }),
    [me, loading, mfaSetupRequired, login, loginMfa, logout, reloadMe],
  );

  return <AuthContext value={value}>{children}</AuthContext>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth, AuthProvider içinde kullanılmalı");
  return ctx;
}
