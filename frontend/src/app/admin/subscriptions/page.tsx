"use client";

import { useState } from "react";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { FEATURES, METRIC_LABELS, METRICS } from "@/components/plans-table";
import { Button } from "@/components/ui/button";
import { Empty, PageHeader } from "@/components/ui/display";
import { Field, Input, Select } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { useAdminChange, useAdminPages, type AdminBusiness } from "@/lib/admin";
import { dateTime, label } from "@/lib/format";
import type { Metric } from "@/lib/types";

const PLANS = ["starter", "professional", "business", "enterprise"];
const STATUSES = ["trialing", "active", "past_due", "cancelled"];

export default function AdminSubscriptionsPage() {
  const query = useAdminPages<AdminBusiness>("/businesses");
  const [editing, setEditing] = useState<AdminBusiness | null>(null);
  const columns: Column<AdminBusiness>[] = [
    { header: "Business", cell: (row) => <span className="font-medium">{row.name}</span> },
    { header: "Plan", cell: (row) => label(row.subscription.plan) },
    { header: "Status", cell: (row) => label(row.subscription.status) },
    {
      header: "Trial ends", secondary: true,
      cell: (row) => (row.subscription.trial_ends_at ? dateTime(row.subscription.trial_ends_at) : "No trial"),
    },
    { header: "Actions", cell: (row) => <Button variant="ghost" size="sm" onClick={() => setEditing(row)}>Change</Button> },
  ];
  return (
    <>
      <PageHeader title="Subscriptions" description="Changes here do not charge anyone. Collecting payment needs a payment provider." />
      <DataTable caption="Subscriptions" columns={columns} rowKey={(row) => row.id} {...pagesProps(query)} empty={<Empty title="No subscriptions yet" />} />
      <Dialog open={!!editing} onOpenChange={(open) => !open && setEditing(null)} title={editing ? `Subscription for ${editing.name}` : "Subscription"}>
        {editing && <SubscriptionForm key={editing.id} business={editing} onDone={() => setEditing(null)} />}
      </Dialog>
    </>
  );
}

const MB = 1024 * 1024;

function limitInput(metric: Metric, value: number | null | undefined) {
  if (value === undefined) return "";
  if (value === null) return "unlimited";
  return String(metric === "knowledge_bytes" ? Math.round(value / MB) : value);
}

function SubscriptionForm({ business, onDone }: { business: AdminBusiness; onDone: () => void }) {
  const { subscription } = business;
  const [plan, setPlan] = useState(subscription.plan);
  const [status, setStatus] = useState<string>(subscription.status);
  const [limits, setLimits] = useState<Record<string, string>>(() =>
    Object.fromEntries(METRICS.map((metric) => [metric, limitInput(metric, subscription.limit_overrides[metric])])),
  );
  const [flags, setFlags] = useState(subscription.feature_flags);
  const save = useAdminChange({ success: "Subscription saved", onSuccess: onDone });

  function overrides() {
    const result: Partial<Record<Metric, number | null>> = {};
    for (const metric of METRICS) {
      const text = limits[metric]?.trim();
      if (!text) continue;
      result[metric] = text === "unlimited" ? null : Number(text) * (metric === "knowledge_bytes" ? MB : 1);
    }
    return result;
  }

  function setFlag(feature: string, value: string) {
    const next = { ...flags };
    if (value) next[feature] = value === "on";
    else delete next[feature];
    setFlags(next);
  }

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate({
          path: `/businesses/${business.id}/subscription`, method: "PATCH",
          body: { plan, status, limit_overrides: overrides(), feature_flags: flags },
        });
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Plan">
          <Select value={plan} onChange={(event) => setPlan(event.target.value)}>
            {PLANS.map((value) => <option key={value} value={value}>{label(value)}</option>)}
          </Select>
        </Field>
        <Field label="Status">
          <Select value={status} onChange={(event) => setStatus(event.target.value)}>
            {STATUSES.map((value) => <option key={value} value={value}>{label(value)}</option>)}
          </Select>
        </Field>
      </div>
      <fieldset className="space-y-3">
        <legend className="mb-1 text-sm font-semibold">Limits for this business</legend>
        <p className="text-sm text-muted-foreground">Leave empty to use the plan&apos;s limit. Type unlimited for no limit.</p>
        <div className="grid gap-3 sm:grid-cols-2">
          {METRICS.map((metric) => (
            <Field key={metric} label={metric === "knowledge_bytes" ? `${METRIC_LABELS[metric]} (MB)` : METRIC_LABELS[metric]}>
              <Input
                pattern="\d{1,12}|unlimited" title="A whole number, or unlimited" value={limits[metric]}
                onChange={(event) => setLimits({ ...limits, [metric]: event.target.value })}
              />
            </Field>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="mb-2 text-sm font-semibold">Features for this business</legend>
        <div className="grid gap-3 sm:grid-cols-2">
          {Object.entries(FEATURES).map(([feature, text]) => (
            <Field key={feature} label={text}>
              <Select value={flags[feature] === undefined ? "" : flags[feature] ? "on" : "off"} onChange={(event) => setFlag(feature, event.target.value)}>
                <option value="">As in the plan</option>
                <option value="on">On</option>
                <option value="off">Off</option>
              </Select>
            </Field>
          ))}
        </div>
      </fieldset>
      <Button type="submit" disabled={save.isPending}>Save subscription</Button>
    </form>
  );
}
