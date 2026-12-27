"use client";

import Link from "next/link";

import { Stat } from "@/components/charts";
import { Await, PageHeader } from "@/components/ui/display";
import { useAdmin, type IntegrationHealth, type PlatformOverview } from "@/lib/admin";
import { number } from "@/lib/format";

export default function AdminOverviewPage() {
  const overview = useAdmin<PlatformOverview>("/overview");
  const health = useAdmin<IntegrationHealth>("/health").data;
  const failed = health?.dead_letters ?? 0;
  return (
    <>
      <PageHeader title="Platform overview" description="Account facts only. Customer conversations are never available here." />
      {failed > 0 && (
        <p role="status" className="mb-6 rounded-lg border border-danger bg-danger-soft p-4 text-sm text-danger">
          {number(failed)} background {failed === 1 ? "task" : "tasks"} failed after every retry.{" "}
          <Link href="/admin/failed-tasks" className="font-medium underline">Review failed tasks</Link>
        </p>
      )}
      <Await query={overview} rows={2}>
        {(data) => (
          <dl className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            <Stat label="Businesses" value={number(data.businesses)} />
            <Stat label="Suspended businesses" value={number(data.suspended_businesses)} />
            <Stat label="Users" value={number(data.users)} />
            <Stat label="On trial" value={number(data.subscriptions.trialing ?? 0)} />
            <Stat label="Active subscriptions" value={number(data.subscriptions.active ?? 0)} />
            <Stat label="Payment overdue" value={number(data.subscriptions.past_due ?? 0)} />
          </dl>
        )}
      </Await>
    </>
  );
}
