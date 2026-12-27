"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Await, PageHeader, Panel, SimulatedBadge } from "@/components/ui/display";
import { Field, Input, Switch, Textarea } from "@/components/ui/form";
import { useBusinessProfile, useTenant, useTenantChange } from "@/lib/data";
import type { Business, Integrations } from "@/lib/types";

export default function AiSettingsPage() {
  const query = useBusinessProfile();
  const mock = useTenant<Integrations>("/integrations").data?.ai_is_mock;
  return (
    <>
      <PageHeader title="AI settings" description="How the AI speaks for your business, and when it steps back.">
        {mock && <SimulatedBadge>Simulated AI</SimulatedBadge>}
      </PageHeader>
      <Await query={query}>
        {(business) => (
          <div className="max-w-3xl space-y-6">
            {business.industry === "healthcare" && <HealthcareNotice approved={business.healthcare_review_approved} />}
            <ReplySettings business={business} />
            <ScoringSettings business={business} />
          </div>
        )}
      </Await>
    </>
  );
}

function HealthcareNotice({ approved }: { approved: boolean }) {
  return (
    <p className="rounded-lg border border-person bg-person-soft p-4 text-sm text-person-ink">
      {approved
        ? "Your privacy and compliance review is approved. The AI may answer general questions about your services. It must never give clinical advice."
        : "Messages about health always go to a person and are never sent to an AI provider. Changing this needs a separate privacy and compliance review by the platform team."}
    </p>
  );
}

function ReplySettings({ business }: { business: Business }) {
  const [ai, setAi] = useState(business.ai);
  const save = useTenantChange<Business>({ success: "AI settings saved" });
  const set = (change: Partial<typeof ai>) => setAi({ ...ai, ...change });
  return (
    <Panel title="Replies">
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate({ path: "", method: "PATCH", body: { ai: { ...ai, model: ai.model?.trim() || null } } });
        }}
      >
        <label className="flex items-center justify-between gap-4">
          <span>
            <span className="block text-sm font-medium">Let the AI answer customers</span>
            <span className="text-sm text-muted-foreground">When this is off, every message waits for a person.</span>
          </span>
          <Switch checked={ai.enabled} onCheckedChange={(enabled) => set({ enabled })} />
        </label>
        <label className="flex items-center justify-between gap-4">
          <span>
            <span className="block text-sm font-medium">Pass complaints to a person</span>
            <span className="text-sm text-muted-foreground">The AI tells the customer that someone will reply, then stops.</span>
          </span>
          <Switch checked={ai.handover_on_complaint} onCheckedChange={(handover_on_complaint) => set({ handover_on_complaint })} />
        </label>
        <Field
          label={`Confidence needed to reply: ${Math.round(ai.confidence_threshold * 100)}%`}
          hint="Below this, a person answers. A higher value means fewer AI replies."
        >
          <input
            type="range" min={0} max={100} step={5} className="w-full accent-[var(--primary)]" value={Math.round(ai.confidence_threshold * 100)}
            onChange={(event) => set({ confidence_threshold: Number(event.target.value) / 100 })}
          />
        </Field>
        <Field label="Instructions" hint="Tone, things to mention and things to avoid. Prices and policies belong in Products and Business settings.">
          <Textarea maxLength={4000} className="min-h-32" value={ai.instructions} onChange={(event) => set({ instructions: event.target.value })} />
        </Field>
        <Field label="Model (optional)" hint="Leave empty for the platform's default. The name must belong to the platform's AI provider.">
          <Input maxLength={100} value={ai.model ?? ""} onChange={(event) => set({ model: event.target.value })} />
        </Field>
        <Button type="submit" disabled={save.isPending}>Save AI settings</Button>
      </form>
    </Panel>
  );
}

const LIMITS = { warm_threshold: [1, 99], hot_threshold: [2, 100], max_ai_adjustment: [0, 50], base_score: [0, 100], ad_lead_bonus: [0, 50] } as const;
type ScoreField = keyof typeof LIMITS;

const SCORE_TEXT: Record<ScoreField, { label: string; hint?: string }> = {
  base_score: { label: "Starting score" },
  ad_lead_bonus: { label: "Extra points for ad leads" },
  warm_threshold: { label: "Warm from" },
  hot_threshold: { label: "Hot from", hint: "Must be higher than warm" },
  max_ai_adjustment: { label: "Most the AI can change", hint: "Your rules decide the rest" },
};

function ScoringSettings({ business }: { business: Business }) {
  const [scoring, setScoring] = useState<Record<ScoreField, number>>(() => {
    const { base_score, ad_lead_bonus, warm_threshold, hot_threshold, max_ai_adjustment } = business.scoring;
    return { base_score, ad_lead_bonus, warm_threshold, hot_threshold, max_ai_adjustment };
  });
  const save = useTenantChange<Business>({ success: "Lead scoring saved" });
  const invalid = scoring.warm_threshold >= scoring.hot_threshold;
  return (
    <Panel title="Lead scoring">
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate({ path: "", method: "PATCH", body: { scoring } });
        }}
      >
        <p className="text-sm text-muted-foreground">Leads score from 0 to 100. The score rises when customers ask about prices, stock or ordering.</p>
        <div className="grid gap-4 sm:grid-cols-2">
          {(Object.keys(SCORE_TEXT) as ScoreField[]).map((name) => (
            <Field
              key={name} label={SCORE_TEXT[name].label} hint={SCORE_TEXT[name].hint}
              error={name === "hot_threshold" && invalid ? "Hot must be higher than warm" : undefined}
            >
              <Input
                type="number" required min={LIMITS[name][0]} max={LIMITS[name][1]} value={scoring[name]}
                onChange={(event) => setScoring({ ...scoring, [name]: Math.trunc(Number(event.target.value)) })}
              />
            </Field>
          ))}
        </div>
        <Button type="submit" disabled={save.isPending || invalid}>Save lead scoring</Button>
      </form>
    </Panel>
  );
}
