"use client";

import { BarsChart } from "@/components/charts";
import { Await, PageHeader } from "@/components/ui/display";
import { useAdmin, type PlatformOverview } from "@/lib/admin";
import { label } from "@/lib/format";

const rows = (counts: Record<string, number>) => Object.entries(counts).map(([name, value]) => ({ name: label(name), value }));

export default function PlatformAnalyticsPage() {
  const query = useAdmin<PlatformOverview>("/overview");
  return (
    <>
      <PageHeader title="Platform analytics" description="Counted from stored subscriptions right now. Demo businesses are included." />
      <Await query={query}>
        {(data) => (
          <div className="grid gap-6 lg:grid-cols-2">
            <BarsChart title="Businesses by plan" label="Businesses" data={rows(data.plans)} />
            <BarsChart title="Businesses by subscription status" label="Businesses" data={rows(data.subscriptions)} />
          </div>
        )}
      </Await>
    </>
  );
}
