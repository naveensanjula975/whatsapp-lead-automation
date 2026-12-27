"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { onAuthStateChanged, signOut as firebaseSignOut, type User } from "firebase/auth";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { api } from "@/lib/api";
import { firebase } from "@/lib/firebase";
import type { BusinessAccess, Permission, Session } from "@/lib/types";

const BUSINESS_KEY = "leadflow.business";

interface SessionState {
  /** undefined while Firebase restores the session. */
  user: User | null | undefined;
  session: Session | undefined;
  error: Error | null;
  business: BusinessAccess | undefined;
  selectBusiness: (id: string) => void;
  refresh: () => Promise<unknown>;
  signOut: () => Promise<void>;
}

const SessionContext = createContext<SessionState | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [user, setUser] = useState<User | null>();
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(
    () =>
      onAuthStateChanged(firebase().auth, (next) => {
        setSelected(localStorage.getItem(BUSINESS_KEY));
        setUser(next);
      }),
    [],
  );

  const query = useQuery({
    queryKey: ["session", user?.uid],
    queryFn: () => api<Session>("/auth/session"),
    enabled: Boolean(user),
    staleTime: 5 * 60_000,
  });

  const selectBusiness = useCallback((id: string) => {
    localStorage.setItem(BUSINESS_KEY, id);
    setSelected(id);
  }, []);

  const { refetch } = query;
  const refresh = useCallback(async () => {
    // A new token picks up a verified email address or changed claims.
    await firebase().auth.currentUser?.reload();
    await firebase().auth.currentUser?.getIdToken(true);
    return refetch();
  }, [refetch]);

  const signOut = useCallback(async () => {
    await firebaseSignOut(firebase().auth);
    localStorage.removeItem(BUSINESS_KEY);
    client.clear();
  }, [client]);

  const session = user ? query.data : undefined;
  const business = session?.businesses.find((b) => b.id === selected) ?? session?.businesses[0];
  const value = useMemo(
    () => ({ user, session, error: query.error, business, selectBusiness, refresh, signOut }),
    [user, session, query.error, business, selectBusiness, refresh, signOut],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside SessionProvider");
  return value;
}

/** The open business. Only for pages inside the dashboard, where one always exists. */
export function useBusiness() {
  const { business } = useSession();
  if (!business) throw new Error("useBusiness must be used inside the dashboard");
  const can = (permission: Permission) => business.permissions.includes(permission);
  return { ...business, can, base: `/businesses/${business.id}` };
}
