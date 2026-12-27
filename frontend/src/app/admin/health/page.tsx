"use client";

import type { ReactNode } from "react";

import { Await, Badge, PageHeader, Panel, SimulatedBadge } from "@/components/ui/display";
import { useAdmin, type IntegrationHealth } from "@/lib/admin";
import { label, number } from "@/lib/format";

export default function IntegrationHealthPage() {
  const query = useAdmin<IntegrationHealth>("/health", { refetchInterval: 30_000 });
  return (
    <>
      <PageHeader title="Integration health" description="Refreshed every 30 seconds." />
      <Await query={query}>
        {(data) => (
          <div className="grid gap-6 lg:grid-cols-2">
            <Panel title="Background work">
              <dl className="divide-y">
                <Row name="Queue (Redis)">
                  <Badge tone={data.redis ? "success" : "danger"}>{data.redis ? "Reachable" : "Not reachable"}</Badge>
                </Row>
                <Row name="Webhooks waiting">{number(data.pending_webhooks)}</Row>
                <Row name="Failed tasks">{number(data.dead_letters)}</Row>
              </dl>
              <p className="mt-3 text-sm text-muted-foreground">Webhooks that keep waiting usually mean that no worker is running.</p>
            </Panel>
            <Panel title="Providers">
              <dl className="divide-y">
                <Row name="WhatsApp"><Provider name={data.whatsapp_provider} /></Row>
                <Row name="AI replies"><Provider name={data.ai_provider} /></Row>
                <Row name="Knowledge search"><Provider name={data.embedding_provider} /></Row>
                <Row name="Ads"><Provider name={data.marketing_provider} /></Row>
              </dl>
              <p className="mt-3 text-sm text-muted-foreground">
                This shows which provider is configured. It does not test the provider&apos;s service.
              </p>
            </Panel>
          </div>
        )}
      </Await>
    </>
  );
}

function Row({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 py-3 text-sm">
      <dt>{name}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  );
}

function Provider({ name }: { name: string }) {
  return name === "mock" ? <SimulatedBadge /> : <>{name === "openai" ? "OpenAI" : label(name)}</>;
}
