import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, setAccessToken, tryRefresh, type AuthResponse, type Membership, type User } from "./api";
import { workspaceRoute } from "./workspaceRoute";

interface AuthState {
  status: "loading" | "anonymous" | "authenticated";
  user: User | null;
  memberships: Membership[];
  activeBusinessId: string | null;
  activeMembership: Membership | null;
  login: (email: string, password: string) => Promise<string>;
  register: (fullName: string, email: string, password: string) => Promise<{ path: string; devToken: string | null }>;
  logout: () => Promise<void>;
  selectWorkspace: (businessId: string) => Promise<void>;
  createBusiness: (payload: Record<string, string>) => Promise<void>;
  routeAfterAuth: () => Promise<string>;
  updateUser: (u: User) => void;
  refreshMemberships: () => Promise<void>;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<AuthState["status"]>("loading");
  const [user, setUser] = useState<User | null>(null);
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [activeBusinessId, setActiveBusinessId] = useState<string | null>(null);
  const booted = useRef(false);

  const loadMemberships = useCallback(async () => {
    const rows = await api<Membership[]>("/businesses");
    setMemberships(rows);
    return rows;
  }, []);

  const selectWorkspace = useCallback(async (businessId: string) => {
    const res = await api<AuthResponse>("/auth/select-business", {
      method: "POST", body: JSON.stringify({ business_id: businessId }),
    });
    setAccessToken(res.access_token);
    queryClient.clear(); // never flash previous workspace data
    setActiveBusinessId(res.active_business_id);
  }, [queryClient]);

  /** Flowchart routing: 0 -> onboarding, 1 -> auto dashboard, many -> select. */
  const routeAfterAuth = useCallback(async (): Promise<string> => {
    const rows = await loadMemberships();
    if (rows.length === 1) await selectWorkspace(rows[0].business.id);
    return workspaceRoute(rows.length);
  }, [loadMemberships, selectWorkspace]);

  useEffect(() => {
    if (booted.current) return;
    booted.current = true;
    (async () => {
      if (await tryRefresh()) {
        try {
          const me = await api<{ user: User; active_business_id: string | null }>("/auth/me");
          setUser(me.user);
          setActiveBusinessId(me.active_business_id);
          await loadMemberships();
          setStatus("authenticated");
          return;
        } catch { /* fall through to anonymous */ }
      }
      setStatus("anonymous");
    })();
  }, [loadMemberships]);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api<AuthResponse>("/auth/login", {
      method: "POST", body: JSON.stringify({ email, password }),
    });
    setAccessToken(res.access_token);
    setUser(res.user);
    setStatus("authenticated");
    return routeAfterAuth();
  }, [routeAfterAuth]);

  const register = useCallback(async (fullName: string, email: string, password: string) => {
    const res = await api<AuthResponse>("/auth/register", {
      method: "POST", body: JSON.stringify({ full_name: fullName, email, password }),
    });
    setAccessToken(res.access_token);
    setUser(res.user);
    setStatus("authenticated");
    const path = await routeAfterAuth();
    return { path, devToken: res.dev_verification_token };
  }, [routeAfterAuth]);

  const logout = useCallback(async () => {
    try { await api("/auth/logout", { method: "POST" }); } catch { /* clear anyway */ }
    setAccessToken(null);
    queryClient.clear();
    setUser(null); setMemberships([]); setActiveBusinessId(null);
    setStatus("anonymous");
  }, [queryClient]);

  const createBusiness = useCallback(async (payload: Record<string, string>) => {
    const created = await api<Membership>("/businesses", {
      method: "POST", body: JSON.stringify(payload),
    });
    await loadMemberships();
    await selectWorkspace(created.business.id);
  }, [loadMemberships, selectWorkspace]);

  const activeMembership = memberships.find((m) => m.business.id === activeBusinessId) ?? null;

  return (
    <Ctx.Provider value={{ status, user, memberships, activeBusinessId, activeMembership,
      login, register, logout, selectWorkspace, createBusiness, routeAfterAuth,
      updateUser: setUser,
      refreshMemberships: async () => { await loadMemberships(); } }}>
      {children}
    </Ctx.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
