"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api, type RequestOptions } from "@/lib/api";
import type { Metric, Page, Subscription } from "@/lib/types";

/** Platform administration data. The backend requires the super_admin claim on every request. */

export interface AdminBusiness {
  id: string;
  name: string;
  industry: string;
  status: "active" | "suspended";
  is_demo: boolean;
  healthcare_review_approved: boolean;
  subscription: Subscription & {
    limit_overrides: Partial<Record<Metric, number | null>>;
    feature_flags: Record<string, boolean>;
  };
}

export interface PlatformOverview {
  businesses: number;
  suspended_businesses: number;
  users: number;
  subscriptions: Record<string, number>;
  plans: Record<string, number>;
}

export interface IntegrationHealth {
  redis: boolean;
  background_work: boolean;
  pending_webhooks: number;
  failed_webhooks: number;
  dead_letters: number;
  whatsapp_provider: string;
  ai_provider: string;
  embedding_provider: string;
  marketing_provider: string;
}

export function useAdmin<T>(path: string, options: { refetchInterval?: number } = {}) {
  return useQuery({
    queryKey: ["admin", path], queryFn: ({ signal }) => api<T>(`/admin${path}`, { signal }), ...options,
  });
}

export function useAdminPages<T>(path: string) {
  const result = useInfiniteQuery({
    queryKey: ["admin", path, "pages"],
    queryFn: ({ pageParam, signal }) => api<Page<T>>(`/admin${path}`, { query: { cursor: pageParam }, signal }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  return { ...result, items: result.data?.pages.flatMap((page) => page.items) ?? [] };
}

export function useAdminChange({ success, onSuccess }: { success: string; onSuccess?: () => void }) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ path, ...options }: RequestOptions & { path: string }) => api(`/admin${path}`, options),
    onSuccess: async () => {
      toast.success(success);
      onSuccess?.();
      await client.invalidateQueries({ queryKey: ["admin"] });
    },
    onError: (error) => toast.error(error.message),
  });
}
