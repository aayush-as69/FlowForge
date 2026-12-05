"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";

const AuthCtx = createContext(null);
export const useAuth = () => useContext(AuthCtx);

export default function AuthProvider({ children }) {
  const router = useRouter();
  const [state, setState] = useState({ loading: true, user: null, permissions: [], isDemo: false, demoEnabled: false, demoRoles: [], orgName: null, apiDocs: false, error: null });

  const refresh = useCallback(async () => {
    try {
      const [me, demoConfig] = await Promise.all([
        api("/auth/me"),
        api("/auth/demo-roles").catch(() => ({ enabled: false, roles: [] })),
      ]);
      setState({ loading: false, user: me.user, permissions: me.permissions, isDemo: me.demo === true,
        demoEnabled: demoConfig.enabled === true, demoRoles: demoConfig.roles || [], orgName: me.org_name || null, apiDocs: !!me.api_docs, error: null });
    } catch (e) {
      if (e.status === 401) router.replace(`/login?next=${encodeURIComponent(window.location.pathname)}`);
      else setState((s) => ({ ...s, loading: false, error: e }));
    }
  }, [router]);

  useEffect(() => { refresh(); }, [refresh]);

  const logout = useCallback(async () => {
    await api("/auth/logout", { method: "POST" }).catch(() => {});
    router.replace("/login");
  }, [router]);

  const switchDemoRole = useCallback(async (role) => {
    const result = await api("/auth/demo-login", { method: "POST", body: { role } });
    await refresh();
    return result;
  }, [refresh]);

  const can = useCallback((p) => state.permissions.includes(p), [state.permissions]);
  return <AuthCtx.Provider value={{ ...state, can, logout, refresh, switchDemoRole }}>{children}</AuthCtx.Provider>;
}
