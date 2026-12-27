"use client";

import { Check, Circle, UserRound } from "lucide-react";
import Link from "next/link";

import { Stat, TrendChart } from "@/components/charts";
import { lastDays } from "@/components/date-range";
import { TemperatureBadge } from "@/components/leads/lead-fields";
import { Await, Empty, ErrorState, Loading, PageHeader, Panel } from "@/components/ui/display";
import { useBusinessProfile, useLive, useTenant } from "@/lib/data";
import { duration, money, number, percent, shortTime } from "@/lib/format";
import { useBusiness } from "@/lib/session";
import type { AnalyticsReport, Conversation, Integrations, KnowledgeDocument, Lead, Page, Product } from "@/lib/types";

export default function OverviewPage() {
  const { name, can } = useBusiness();
  return (
    <>
      <PageHeader title="Overview" description={`What is happening at ${name} now.`} />
      <div className="space-y-6">
        {can("integrations:manage") && <SetupSteps />}
        <div className="grid gap-6 lg:grid-cols-2">
          <WaitingForPerson />
          <LatestLeads />
        </div>
        {can("analytics:read") && <Week />}
      </div>
    </>
  );
}

function SetupSteps() {
  const integrations = useTenant<Integrations>("/integrations");
  const products = useTenant<Page<Product>>("/products", { limit: 1 });
  const knowledge = useTenant<Page<KnowledgeDocument>>("/knowledge");
  if (!integrations.data || !products.data || !knowledge.data) return null;
  const steps = [
    { done: integrations.data.whatsapp_numbers.length > 0, href: "/app/integrations", text: "Connect a WhatsApp number" },
    { done: products.data.items.length > 0, href: "/app/products", text: "Add your products and prices" },
    { done: knowledge.data.items.length > 0, href: "/app/knowledge", text: "Add answers to common questions" },
  ];
  if (steps.every((step) => step.done)) return null;
  return (
    <Panel title="Finish setting up">
      <ul className="space-y-1">
        {steps.map((step) => (
          <li key={step.href}>
            <Link href={step.href} className="flex items-center gap-3 rounded-md px-2 py-2 hover:bg-muted">
              {step.done ? <Check aria-hidden className="size-4 text-success" /> : <Circle aria-hidden className="size-4 text-muted-foreground" />}
              <span className={step.done ? "text-muted-foreground" : "font-medium"}>{step.text}</span>
              <span className="sr-only">{step.done ? "(done)" : "(to do)"}</span>
            </Link>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function WaitingForPerson() {
  const timezone = useBusinessProfile().data?.timezone;
  const live = useLive<Conversation>("conversations", {
    where: [["needs_human", "==", true]], orderBy: "last_message_at", limit: 6,
  });
  return (
    <Panel title="Waiting for a person">
      {live.error ? (
        <ErrorState error={live.error} />
      ) : !live.items ? (
        <Loading rows={3} />
      ) : !live.items.length ? (
        <Empty icon={UserRound} title="Nobody is waiting">When the AI needs help, the conversation appears here.</Empty>
      ) : (
        <ul className="divide-y">
          {live.items.map((item) => (
            <li key={item.id}>
              <Link href={`/app/conversations?id=${item.id}`} className="block border-l-4 border-l-person px-3 py-2.5 hover:bg-muted">
                <span className="flex justify-between gap-2 text-sm">
                  <span className="truncate font-medium">{item.customer_name || "Unknown customer"}</span>
                  <span className="shrink-0 text-muted-foreground">{shortTime(item.last_message_at, timezone)}</span>
                </span>
                <span className="block truncate text-sm text-muted-foreground">{item.last_message_text}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function LatestLeads() {
  const live = useLive<Lead>("leads", { orderBy: "last_interaction_at", limit: 6 });
  return (
    <Panel title="Latest leads">
      {live.error ? (
        <ErrorState error={live.error} />
      ) : !live.items ? (
        <Loading rows={3} />
      ) : !live.items.length ? (
        <Empty title="No leads yet">A lead is created when a customer sends you a WhatsApp message.</Empty>
      ) : (
        <ul className="divide-y">
          {live.items.map((lead) => (
            <li key={lead.id}>
              <Link href={`/app/leads?id=${lead.id}`} className="flex items-center justify-between gap-3 px-3 py-2.5 hover:bg-muted">
                <span className="min-w-0">
                  <span className="block truncate text-sm font-medium">{lead.name || "Unnamed lead"}</span>
                  <span className="block truncate text-sm text-muted-foreground">
                    {lead.referral?.headline ?? lead.phone ?? "Phone number not shared"}
                  </span>
                </span>
                <TemperatureBadge lead={lead} />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Week() {
  const profile = useBusinessProfile().data;
  const query = useTenant<AnalyticsReport>("/analytics", { ...lastDays(7, profile?.timezone) }, { enabled: Boolean(profile) });
  return (
    <section aria-labelledby="week">
      <h2 id="week" className="mb-4 text-lg font-semibold">Last 7 days</h2>
      <Await query={query} rows={3}>
        {(report) => (
          <div className="space-y-6">
            <dl className="grid grid-cols-2 gap-6 md:grid-cols-4">
              <Stat label="New leads" value={number(report.totals.leads_new ?? 0)} />
              <Stat label="Conversion rate" value={percent(report.conversion_rate)} />
              <Stat label="Average response time" value={duration(report.average_response_seconds)} />
              <Stat label="Revenue" value={money(report.totals.revenue_minor ?? 0, profile?.currency ?? "LKR")} />
            </dl>
            <TrendChart
              title="Messages by day"
              data={report.days.map((d) => ({
                date: d.date, received: d.counters.messages_in ?? 0, sent: d.counters.messages_out ?? 0,
              }))}
              series={[{ key: "received", label: "Received" }, { key: "sent", label: "Sent" }]}
            />
          </div>
        )}
      </Await>
    </section>
  );
}
