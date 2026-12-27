"use client";

import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { Await } from "@/components/ui/display";
import { api } from "@/lib/api";
import { bytes, number } from "@/lib/format";
import type { Metric, Plan } from "@/lib/types";

export const METRIC_LABELS: Record<Metric, string> = {
  whatsapp_numbers: "WhatsApp numbers",
  team_members: "Team members",
  monthly_messages: "Messages each month",
  monthly_ai_tokens: "AI tokens each month",
  automations: "Automations",
  knowledge_bytes: "Knowledge base storage",
};
export const METRICS = Object.keys(METRIC_LABELS) as Metric[];

export function limitText(metric: Metric, value: number | null) {
  if (value === null) return "Unlimited";
  return metric === "knowledge_bytes" ? bytes(value) : number(value);
}

export const FEATURES: Record<string, string> = {
  inbox: "Shared inbox", crm: "Lead pipeline", ai_replies: "AI replies", campaign_analytics: "Ad campaign reports",
  website_import: "Website import", lead_forms: "Facebook Lead Forms",
};

/** Limits come from the API, so this page and the enforced limits cannot disagree. */
export function PlansTable({ footer }: { footer?: (plan: Plan) => ReactNode }) {
  const query = useQuery({ queryKey: ["plans"], queryFn: () => api<Plan[]>("/plans") });
  return (
    <Await query={query}>
      {(plans) => (
        <div className="overflow-x-auto rounded-lg border bg-surface" tabIndex={0} role="region" aria-label="Plans">
          <table className="w-full min-w-160 text-sm">
            <caption className="sr-only">What each plan includes</caption>
            <thead>
              <tr className="border-b text-left">
                <td className="p-4" />
                {plans.map((plan) => (
                  <th key={plan.id} scope="col" className="p-4 text-base font-semibold">{plan.name}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {METRICS.map((metric) => (
                <tr key={metric}>
                  <th scope="row" className="p-4 text-left font-medium">{METRIC_LABELS[metric]}</th>
                  {plans.map((plan) => (
                    <td key={plan.id} className="p-4 tabular-nums">{limitText(metric, plan.limits[metric])}</td>
                  ))}
                </tr>
              ))}
              {Object.entries(FEATURES).map(([feature, text]) => (
                <tr key={feature}>
                  <th scope="row" className="p-4 text-left font-medium">{text}</th>
                  {plans.map((plan) => (
                    <td key={plan.id} className="p-4">
                      {plan.features.includes(feature) ? "Included" : <span className="text-muted-foreground">Not included</span>}
                    </td>
                  ))}
                </tr>
              ))}
              {footer && (
                <tr>
                  <td />
                  {plans.map((plan) => (
                    <td key={plan.id} className="p-4">{footer(plan)}</td>
                  ))}
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </Await>
  );
}
