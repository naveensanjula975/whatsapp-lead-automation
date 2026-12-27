"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  collection, doc, limit, onSnapshot, orderBy, query as firestoreQuery, Timestamp, where, type QueryConstraint,
} from "firebase/firestore";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { api, type RequestOptions } from "@/lib/api";
import { firebase } from "@/lib/firebase";
import { useBusiness } from "@/lib/session";
import type { Business, Member, Page } from "@/lib/types";

type Query = RequestOptions["query"];

/** Read one resource of the open business. */
export function useTenant<T>(path: string, query?: Query, options: { enabled?: boolean; refetchInterval?: number } = {}) {
  const { base, id } = useBusiness();
  return useQuery({
    queryKey: [id, path, query],
    queryFn: ({ signal }) => api<T>(`${base}${path}`, { query, signal }),
    ...options,
  });
}

/** Read a cursor-paginated list of the open business. */
export function useTenantPages<T>(path: string, query?: Query, options: { refetchInterval?: number } = {}) {
  const { base, id } = useBusiness();
  const result = useInfiniteQuery({
    queryKey: [id, path, "pages", query],
    queryFn: ({ pageParam, signal }) =>
      api<Page<T>>(`${base}${path}`, { query: { ...query, cursor: pageParam }, signal }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    ...options,
  });
  return { ...result, items: result.data?.pages.flatMap((page) => page.items) ?? [] };
}

interface Change<T> {
  /** Shown as a toast. Leave out when the screen already shows the change. */
  success?: string;
  onSuccess?: (result: T) => void;
}

/** Change something in the open business, then refresh what is on screen. */
export function useTenantChange<T = unknown>({ success, onSuccess }: Change<T> = {}) {
  const { base, id } = useBusiness();
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, ...options }: RequestOptions & { path: string }) => api<T>(`${base}${path}`, options),
    onSuccess: async (result) => {
      if (success) toast.success(success);
      onSuccess?.(result);
      await client.invalidateQueries({ queryKey: [id] });
    },
    onError: (error) => toast.error(error.message),
  });
}

export const useBusinessProfile = () => useTenant<Business>("");
export const useMembers = () => useTenant<Member[]>("/members");

export function memberName(members: Member[] | undefined, uid: string | null) {
  if (!uid) return "Unassigned";
  const member = members?.find((m) => m.uid === uid);
  return member?.name ?? member?.email ?? "Former team member";
}

// --- Real-time data ---

/** Firestore timestamps become ISO strings, so live rows match the API's types. */
export function toApiShape(value: unknown): unknown {
  if (value instanceof Timestamp) return value.toDate().toISOString();
  if (Array.isArray(value)) return value.map(toApiShape);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, toApiShape(item)]));
  }
  return value;
}

type Condition = [field: string, op: "==" | "in", value: string | boolean | string[]];

interface LiveOptions {
  where?: Condition[];
  orderBy: string;
  limit?: number;
  enabled?: boolean;
}

/** Listen to one tenant document. `item` is null when it does not exist. */
export function useLiveDocument<T>(name: string, documentId: string) {
  const { id } = useBusiness();
  const path = `businesses/${id}/${name}/${documentId}`;
  const [state, setState] = useState<{ path: string; item?: T | null; error?: Error }>({ path: "" });

  useEffect(
    () =>
      onSnapshot(
        doc(firebase().db, path),
        (snapshot) => setState({ path, item: snapshot.exists() ? (toApiShape(snapshot.data()) as T) : null }),
        (error) => setState({ path, error }),
      ),
    [path],
  );

  const current = state.path === path ? state : undefined;
  return { item: current?.item, error: current?.error };
}

/** Listen to a tenant collection. Firestore rules check membership. */
export function useLive<T>(name: string, options: LiveOptions) {
  const { id } = useBusiness();
  const key = JSON.stringify([id, name, options]);
  const [state, setState] = useState<{ key: string; items?: T[]; error?: Error }>({ key: "" });

  useEffect(() => {
    const [businessId, collectionName, settings] = JSON.parse(key) as [string, string, LiveOptions];
    if (settings.enabled === false) return;
    const constraints: QueryConstraint[] = (settings.where ?? []).map(([field, op, value]) => where(field, op, value));
    constraints.push(orderBy(settings.orderBy, "desc"), limit(settings.limit ?? 50));
    const source = collection(firebase().db, "businesses", businessId, collectionName);
    return onSnapshot(
      firestoreQuery(source, ...constraints),
      (snapshot) => setState({ key, items: snapshot.docs.map((row) => toApiShape(row.data()) as T) }),
      (error) => setState({ key, error }),
    );
  }, [key]);

  // Rows from a previous query must never show under a new one.
  const current = state.key === key ? state : undefined;
  return { items: current?.items, error: current?.error };
}
