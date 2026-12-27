"use client";

import { Megaphone } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { BarsChart } from "@/components/charts";
import { DataTable, type Column } from "@/components/data-table";
import { DateRange, useDateRange } from "@/components/date-range";
import { ExportButton } from "@/components/export-button";
import { Empty, PageHeader, SimulatedBadge } from "@/components/ui/display";
import { Field, Select } from "@/components/ui/form";
import { useBusinessProfile, useTenant } from "@/lib/data";
import { money, number, UNAVAILABLE } from "@/lib/format";
import { useBusiness } from "@/lib/session";
import type { CampaignRow } from "@/lib/types";

const Missing = () => <span className="text-muted-foreground">{UNAVAILABLE}</span>;

export default function CampaignsPage() {
  const { can } = useBusiness();
  const profile = useBusinessProfile().data;
  const currency = profile?.currency ?? "LKR";
  const { range, setRange } = useDateRange(profile?.timezone);
  const query = useTenant<CampaignRow[]>("/campaigns", { ...range }, { enabled: Boolean(profile) });
  const rows = query.data ?? [];
  const missingSpend = rows.some((row) => row.spend_minor === null);

  const spend = (row: CampaignRow, value: number | null) =>
    value === null ? <Missing /> : money(value, row.spend_currency ?? currency);
  const columns: Column<CampaignRow>[] = [
    {
      header: "Campaign",
      cell: (row) => (
        <span>
          <span className="block font-medium">{row.campaign_name}</span>
          {row.is_simulated && <SimulatedBadge>Simulated spend</SimulatedBadge>}
        </span>
      ),
    },
    { header: "Leads", cell: (row) => number(row.leads), numeric: true },
    { header: "Qualified", cell: (row) => number(row.qualified), numeric: true, secondary: true },
    { header: "Converted", cell: (row) => number(row.converted), numeric: true },
    { header: "Revenue", cell: (row) => money(row.revenue_minor, currency), numeric: true },
    { header: "Spend", cell: (row) => spend(row, row.spend_minor), numeric: true, secondary: true },
    { header: "Cost per lead", cell: (row) => spend(row, row.cost_per_lead_minor), numeric: true, secondary: true },
    { header: "Cost per conversion", cell: (row) => spend(row, row.cost_per_conversion_minor), numeric: true, secondary: true },
    {
      header: "Return on ad spend", numeric: true, secondary: true,
      cell: (row) => (row.return_on_ad_spend === null ? <Missing /> : `${row.return_on_ad_spend.toFixed(2)}×`),
    },
  ];

  return (
    <>
      <PageHeader title="Campaigns" description="Which Facebook and Instagram ads bring customers, and what those customers spend.">
        <ExportButton path="/campaigns/export" filename="campaigns.csv" query={{ ...range }} />
      </PageHeader>
      <div className="mb-6"><DateRange range={range} onChange={setRange} timezone={profile?.timezone} /></div>
      {missingSpend && (
        <p className="mb-4 rounded-md border p-3 text-sm">
          Some costs are unavailable because Meta has not supplied spend for those ads.{" "}
          {can("integrations:manage") && (
            <Link href="/app/integrations" className="text-primary underline underline-offset-4">Check the Meta ads connection</Link>
          )}
        </p>
      )}
      <div className="space-y-6">
        {rows.length > 0 && <CampaignChart rows={rows} currency={currency} />}
        <DataTable
          caption="Campaign performance" columns={columns} rows={rows} rowKey={(row) => row.campaign_id ?? row.campaign_name}
          loading={query.isPending} error={query.error} onRetry={() => void query.refetch()}
          empty={
            <Empty icon={Megaphone} title="No ad leads in this period">
              When a customer messages you from a Click-to-WhatsApp ad, its campaign appears here.
            </Empty>
          }
        />
      </div>
    </>
  );
}

function CampaignChart({ rows, currency }: { rows: CampaignRow[]; currency: string }) {
  const [metric, setMetric] = useState<"leads" | "converted" | "revenue_minor">("leads");
  const names = { leads: "Leads", converted: "Converted leads", revenue_minor: "Revenue" };
  const isMoney = metric === "revenue_minor";
  return (
    <div className="space-y-3">
      <Field label="Compare campaigns by" className="max-w-xs">
        <Select value={metric} onChange={(event) => setMetric(event.target.value as typeof metric)}>
          {Object.entries(names).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
        </Select>
      </Field>
      <BarsChart
        title={`${names[metric]} by campaign`} label={names[metric]}
        data={rows.map((row) => ({ name: row.campaign_name, value: row[metric] }))}
        format={isMoney ? (value) => money(value, currency) : undefined}
      />
    </div>
  );
}
