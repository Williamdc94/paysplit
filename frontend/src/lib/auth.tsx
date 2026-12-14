import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, session } from "./api";
import type { AuthResponse, User } from "./types";

type Status = "loading" | "authenticated" | "anonymous";

type AuthContextValue = {
  status: Status;
  user: User | null;
  signIn: (email: string, password: string) => Promise<User>;
  signUp: (data: SignUpData) => Promise<{ email: string; email_sent: boolean }>;
  verifyEmail: (email: string, code: string) => Promise<User>;
  resendCode: (email: string) => Promise<void>;
  signOut: () => Promise<void>;
  setUser: (user: User) => void;
  reloadUser: () => Promise<void>;
};

export type SignUpData = { first_name: string; last_name: string; email: string; phone: string; password: string };

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<Status>(session.hasRefreshToken() ? "loading" : "anonymous");
  const [user, setUserState] = useState<User | null>(null);

  const finish = useCallback((data: AuthResponse) => {
    session.start(data.access, data.refresh);
    setUserState(data.user);
    setStatus("authenticated");
    return data.user;
  }, []);

  const dropSession = useCallback(() => {
    session.clear();
    queryClient.clear();
    setUserState(null);
    setStatus("anonymous");
  }, [queryClient]);

  useEffect(() => {
    session.onLost(dropSession);
    if (!session.hasRefreshToken()) return;
    api<User>("/api/auth/me/")
      .then((me) => {
        setUserState(me);
        setStatus("authenticated");
      })
      .catch(() => {
        // Expired/revoked refresh token -> signed out. A network error also lands here; with no
        // user we can't show the app, so fall back to the sign-in page (the token is kept).
        if (!session.hasRefreshToken()) dropSession();
        else setStatus("anonymous");
      });
  }, [dropSession]);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      signIn: async (email, password) =>
        finish(await api<AuthResponse>("/api/auth/login/", { method: "POST", auth: false, body: { email, password } })),
      signUp: (data) => api("/api/auth/register/", { method: "POST", auth: false, body: { ...data, country: "NG" } }),
      verifyEmail: async (email, code) =>
        finish(await api<AuthResponse>("/api/auth/verify-email/", { method: "POST", auth: false, body: { email, code } })),
      resendCode: async (email) => {
        await api("/api/auth/resend-otp/", { method: "POST", auth: false, body: { email } });
      },
      signOut: async () => {
        const refresh = session.refreshToken();
        try {
          if (refresh) await api("/api/auth/logout/", { method: "POST", body: { refresh } });
        } catch {
          /* signing out locally is what matters */
        }
        dropSession();
      },
      setUser: setUserState,
      reloadUser: async () => setUserState(await api<User>("/api/auth/me/")),
    }),
    [status, user, finish, dropSession],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
