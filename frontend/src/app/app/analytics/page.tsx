"use client";

import { BarsChart, Stat, TrendChart } from "@/components/charts";
import { DataTable, type Column } from "@/components/data-table";
import { DateRange, useDateRange } from "@/components/date-range";
import { ExportButton } from "@/components/export-button";
import { Await, Empty, PageHeader } from "@/components/ui/display";
import { memberName, useBusinessProfile, useMembers, useTenant } from "@/lib/data";
import { duration, label, money, number, percent } from "@/lib/format";
import type { AnalyticsReport, Member } from "@/lib/types";

export default function AnalyticsPage() {
  const profile = useBusinessProfile().data;
  const members = useMembers().data;
  const { range, setRange } = useDateRange(profile?.timezone);
  const query = useTenant<AnalyticsReport>("/analytics", { ...range }, { enabled: Boolean(profile) });
  return (
    <>
      <PageHeader title="Analytics" description="Counted from what happened in your conversations, leads and orders.">
        <ExportButton path="/analytics/export" filename="analytics.csv" query={{ ...range }} />
      </PageHeader>
      <div className="mb-6"><DateRange range={range} onChange={setRange} timezone={profile?.timezone} /></div>
      <Await query={query}>
        {(report) => <Report report={report} currency={profile?.currency ?? "LKR"} members={members} />}
      </Await>
    </>
  );
}

function Report({ report, currency, members }: { report: AnalyticsReport; currency: string; members?: Member[] }) {
  const total = (metric: string) => report.totals[metric] ?? 0;
  const cost = report.estimated_ai_cost_usd;
  const day = (metrics: Record<string, string>) =>
    report.days.map((point) => ({
      date: point.date,
      ...Object.fromEntries(Object.entries(metrics).map(([key, metric]) => [key, point.counters[metric] ?? 0])),
    }));

  return (
    <div className="space-y-8">
      <dl className="grid grid-cols-2 gap-x-6 gap-y-8 md:grid-cols-3 xl:grid-cols-5">
        <Stat label="Total leads" value={number(report.all_leads)} hint="All time" />
        <Stat label="New leads" value={number(total("leads_new"))} />
        <Stat label="Hot leads" value={number(total("leads_hot"))} hint="Became hot" />
        <Stat label="Converted leads" value={number(total("leads_converted"))} />
        <Stat label="Conversion rate" value={percent(report.conversion_rate)} hint="Converted out of new" />
        <Stat label="Total conversations" value={number(report.all_conversations)} hint="All time" />
        <Stat label="Automated replies" value={number(total("messages_automated"))} />
        <Stat label="Human replies" value={number(total("messages_human"))} />
        <Stat label="Average response time" value={duration(report.average_response_seconds)} />
        <Stat label="Delivery success" value={percent(report.delivery_success_rate)} hint="Delivered or failed only" />
        <Stat label="Revenue" value={money(total("revenue_minor"), currency)} hint={`${number(total("orders"))} confirmed orders`} />
        <Stat label="AI tokens" value={number(total("ai_input_tokens") + total("ai_output_tokens"))} />
        <Stat
          label="Estimated AI cost" value={cost === null ? "Unavailable" : `USD ${cost.toFixed(2)}`}
          hint={cost === null ? "No model prices are configured" : undefined}
        />
      </dl>

      <div className="grid gap-6 xl:grid-cols-2">
        <TrendChart
          title="Leads by day" data={day({ created: "leads_new", converted: "leads_converted" })}
          series={[{ key: "created", label: "New" }, { key: "converted", label: "Converted" }]}
        />
        <TrendChart
          title="Replies by day" data={day({ automated: "messages_automated", human: "messages_human" })}
          series={[{ key: "automated", label: "Automated" }, { key: "human", label: "Human" }]}
        />
        <BarsChart
          title="Conversion funnel" label="Leads" data={report.funnel.map((step) => ({ name: step.stage, value: step.count }))}
        />
        <BarsChart
          title="New leads by source" label="Leads"
          data={Object.entries(report.by_source)
            .map(([source, counters]) => ({ name: label(source), value: counters.leads_new ?? 0 }))
            .sort((a, b) => b.value - a.value)}
        />
      </div>
      <p className="text-sm text-muted-foreground">
        The funnel counts what happened in this period, so a lead that arrived earlier can convert here.
      </p>
      <AgentTable report={report} currency={currency} members={members} />
    </div>
  );
}

function AgentTable({ report, currency, members }: { report: AnalyticsReport; currency: string; members?: Member[] }) {
  type Row = [uid: string, counters: Record<string, number>];
  const columns: Column<Row>[] = [
    { header: "Team member", cell: ([uid]) => memberName(members, uid) },
    { header: "Replies", cell: ([, c]) => number(c.messages_human ?? 0), numeric: true },
    {
      header: "Average response", numeric: true,
      cell: ([, c]) => (c.responses ? duration((c.response_seconds ?? 0) / c.responses) : "Unavailable"),
    },
    { header: "Converted leads", cell: ([, c]) => number(c.leads_converted ?? 0), numeric: true },
    { header: "Revenue", cell: ([, c]) => money(c.revenue_minor ?? 0, currency), numeric: true },
  ];
  return (
    <section aria-labelledby="agents">
      <h2 id="agents" className="mb-3 text-lg font-semibold">Team performance</h2>
      <DataTable
        caption="Team performance" columns={columns} rows={Object.entries(report.by_agent)} rowKey={([uid]) => uid}
        empty={<Empty title="No team activity in this period">Replies and conversions by your team appear here.</Empty>}
      />
    </section>
  );
}
