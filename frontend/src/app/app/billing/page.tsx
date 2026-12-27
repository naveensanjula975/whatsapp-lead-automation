"use client";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { limitText, METRIC_LABELS, METRICS, PlansTable } from "@/components/plans-table";
import { Button } from "@/components/ui/button";
import { Await, Badge, Empty, PageHeader, Panel, type Tone } from "@/components/ui/display";
import { useBusinessProfile, useTenant, useTenantChange, useTenantPages } from "@/lib/data";
import { bytes, dateTime, label, money, number } from "@/lib/format";
import type { Metric, Subscription, Usage } from "@/lib/types";
import { cn } from "@/lib/utils";

const TONES: Record<Subscription["status"], Tone> = { trialing: "ai", active: "success", past_due: "danger", cancelled: "neutral" };

interface Invoice {
  id: string;
  number: string;
  amount_minor: number;
  currency: string;
  status: string;
  hosted_url: string | null;
  created_at: string;
}

export default function BillingPage() {
  const timezone = useBusinessProfile().data?.timezone;
  const usage = useTenant<Usage>("/billing/usage");
  const invoices = useTenantPages<Invoice>("/billing/invoices");
  const checkout = useTenantChange<{ url: string }>({
    onSuccess: ({ url }) => {
      if (url.startsWith("https://")) window.location.assign(url);
    },
  });
  const columns: Column<Invoice>[] = [
    {
      header: "Invoice",
      cell: (row) => row.hosted_url?.startsWith("https://")
        ? <a href={row.hosted_url} target="_blank" rel="noopener noreferrer" className="underline">{row.number}</a>
        : row.number,
    },
    { header: "Amount", cell: (row) => money(row.amount_minor, row.currency), numeric: true },
    { header: "Status", cell: (row) => label(row.status) },
    { header: "Date", cell: (row) => dateTime(row.created_at, timezone), secondary: true },
  ];

  return (
    <>
      <PageHeader title="Billing" />
      <div className="space-y-8">
        <Await query={usage}>
          {(data) => (
            <Panel
              title={`${data.plan.name} plan`}
              action={<Badge tone={TONES[data.subscription.status]}>{data.subscription.status === "trialing" ? "Trial" : label(data.subscription.status)}</Badge>}
            >
              {data.subscription.status === "trialing" && data.subscription.trial_ends_at && (
                <p className="mb-4 text-sm">Your trial ends on {dateTime(data.subscription.trial_ends_at, timezone)}.</p>
              )}
              <ul className="grid gap-x-10 gap-y-5 md:grid-cols-2">
                {METRICS.map((metric) => <UsageBar key={metric} metric={metric} used={data.used[metric] ?? 0} limit={data.limits[metric]} />)}
              </ul>
              <p className="mt-4 text-sm text-muted-foreground">Monthly figures are for {data.period} and restart on the first day of each month (UTC).</p>
            </Panel>
          )}
        </Await>
        <section>
          <h2 className="mb-3 text-lg font-semibold">Change plan</h2>
          <PlansTable
            footer={(plan) =>
              plan.id === usage.data?.plan.id ? (
                <span className="text-sm font-medium">Your plan</span>
              ) : (
                <Button variant="outline" size="sm" disabled={checkout.isPending} onClick={() => checkout.mutate({ path: "/billing/checkout", method: "POST", body: { plan: plan.id } })}>
                  Choose {plan.name}
                </Button>
              )
            }
          />
        </section>
        <section>
          <h2 className="mb-3 text-lg font-semibold">Invoices</h2>
          <DataTable caption="Invoices" columns={columns} rowKey={(row) => row.id} {...pagesProps(invoices)} empty={<Empty title="No invoices yet" />} />
        </section>
      </div>
    </>
  );
}

function UsageBar({ metric, used, limit }: { metric: Metric; used: number; limit: number | null }) {
  const share = limit ? Math.min(1, used / limit) : 0;
  const usedText = metric === "knowledge_bytes" ? bytes(used) : number(used);
  return (
    <li>
      <p className="flex justify-between gap-2 text-sm">
        <span className="font-medium">{METRIC_LABELS[metric]}</span>
        <span className="text-muted-foreground">{usedText} of {limitText(metric, limit).toLowerCase()}</span>
      </p>
      {limit !== null && (
        <div
          role="progressbar" aria-label={METRIC_LABELS[metric]} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share * 100)}
          className="mt-2 h-2 rounded-full bg-muted"
        >
          <div className={cn("h-full rounded-full", share >= 0.9 ? "bg-danger" : "bg-primary")} style={{ width: `${share * 100}%` }} />
        </div>
      )}
      {share >= 1 && <p className="mt-1 text-sm text-danger">You have reached this limit.</p>}
    </li>
  );
}
