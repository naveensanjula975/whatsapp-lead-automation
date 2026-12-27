"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Await, Badge, Empty, PageHeader, Panel, SimulatedBadge } from "@/components/ui/display";
import { Field, Input } from "@/components/ui/form";
import { Confirm, Dialog } from "@/components/ui/overlay";
import { useTenant, useTenantChange } from "@/lib/data";
import { label } from "@/lib/format";
import type { Integrations } from "@/lib/types";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export default function IntegrationsPage() {
  const query = useTenant<Integrations>("/integrations");
  return (
    <>
      <PageHeader title="Integrations" description="Access tokens are encrypted on our server and are never shown again, not even to you." />
      <Await query={query}>
        {(data) => (
          <div className="space-y-6">
            {(data.whatsapp_is_mock || data.ai_is_mock || data.marketing_is_mock) && <SimulationNotice data={data} />}
            <WhatsApp data={data} />
            <Marketing data={data} />
          </div>
        )}
      </Await>
    </>
  );
}

function SimulationNotice({ data }: { data: Integrations }) {
  const simulated = [
    data.whatsapp_is_mock && "WhatsApp messages", data.ai_is_mock && "AI replies", data.marketing_is_mock && "ad details and spend",
  ].filter(Boolean);
  return (
    <div className="rounded-lg border border-dashed border-control p-4">
      <SimulatedBadge>Simulation mode</SimulatedBadge>
      <p className="mt-2 text-sm">
        On this server these are simulated: {simulated.join(", ")}. Simulated messages never reach a real phone.
      </p>
    </div>
  );
}

function WhatsApp({ data }: { data: Integrations }) {
  const [connecting, setConnecting] = useState(false);
  const remove = useTenantChange({ success: "Number disconnected" });
  return (
    <Panel title="WhatsApp numbers" action={<Button size="sm" onClick={() => setConnecting(true)}>Connect number</Button>}>
      {data.whatsapp_numbers.length ? (
        <ul className="divide-y">
          {data.whatsapp_numbers.map((number) => (
            <li key={number.id} className="flex flex-wrap items-center gap-3 py-3 text-sm">
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{number.display_phone_number || number.id}</span>
                <span className="text-muted-foreground">{number.verified_name || "No display name"}</span>
              </span>
              {number.is_mock && <SimulatedBadge />}
              <Badge>Quality: {number.quality_rating ? label(number.quality_rating.toLowerCase()) : "unavailable"}</Badge>
              <Confirm
                title="Disconnect this number?" action="Disconnect" onConfirm={() => remove.mutate({ path: `/integrations/whatsapp/${number.id}`, method: "DELETE" })}
                description="New messages to it will no longer appear here, and nothing can be sent from it. Past conversations stay."
              >
                <Button variant="ghost" size="sm">Disconnect</Button>
              </Confirm>
            </li>
          ))}
        </ul>
      ) : (
        <Empty title="No number connected">Connect your WhatsApp Business number to start receiving messages.</Empty>
      )}
      <div className="mt-4 border-t pt-4 text-sm">
        <p className="font-medium">Webhook address for your Meta app</p>
        <code className="mt-1 block overflow-x-auto rounded bg-muted px-3 py-2">{API}{data.webhook_path}</code>
        <p className="mt-1 text-muted-foreground">
          The platform administrator sets this once in the Meta app dashboard, and subscribes it to the messages field.
        </p>
      </div>
      <Dialog open={connecting} onOpenChange={setConnecting} title="Connect number" description="These values are in your Meta app, under WhatsApp, API setup.">
        <NumberForm onDone={() => setConnecting(false)} />
      </Dialog>
    </Panel>
  );
}

function NumberForm({ onDone }: { onDone: () => void }) {
  const [form, setForm] = useState({ phone_number_id: "", waba_id: "", access_token: "" });
  const connect = useTenantChange({ success: "Number connected", onSuccess: onDone });
  const field = (name: keyof typeof form) => ({
    value: form[name], onChange: (event: { target: { value: string } }) => setForm({ ...form, [name]: event.target.value.trim() }),
  });
  return (
    <form
      className="space-y-4" autoComplete="off"
      onSubmit={(event) => {
        event.preventDefault();
        connect.mutate({ path: "/integrations/whatsapp", method: "POST", body: form });
      }}
    >
      <Field label="Phone number ID" hint="Digits only. This is not the phone number itself.">
        <Input required inputMode="numeric" pattern="\d{5,30}" {...field("phone_number_id")} />
      </Field>
      <Field label="WhatsApp Business Account ID"><Input required inputMode="numeric" pattern="\d{5,30}" {...field("waba_id")} /></Field>
      <Field label="Access token" hint="Use a permanent system-user token. A temporary token stops working within a day.">
        <Input type="password" required minLength={10} autoComplete="off" {...field("access_token")} />
      </Field>
      <Button type="submit" disabled={connect.isPending}>{connect.isPending ? "Checking with Meta" : "Connect number"}</Button>
    </form>
  );
}

function Marketing({ data }: { data: Integrations }) {
  const [connecting, setConnecting] = useState(false);
  const remove = useTenantChange({ success: "Meta ads disconnected" });
  const marketing = data.marketing;
  return (
    <Panel
      title="Meta ads"
      action={<Button size="sm" variant={marketing ? "outline" : "default"} onClick={() => setConnecting(true)}>{marketing ? "Replace token" : "Connect ads"}</Button>}
    >
      {marketing ? (
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <p className="flex-1">
            Connected. {marketing.page_id ? `Lead forms arrive from page ${marketing.page_id}.` : "Lead forms are not set up."}
          </p>
          {marketing.is_mock && <SimulatedBadge />}
          <Confirm
            title="Disconnect Meta ads?" action="Disconnect" onConfirm={() => remove.mutate({ path: "/integrations/marketing", method: "DELETE" })}
            description="Campaign names and spend stop updating, and lead forms stop arriving. Figures you already have stay."
          >
            <Button variant="ghost" size="sm">Disconnect</Button>
          </Confirm>
        </div>
      ) : (
        <Empty title="Ads are not connected">
          Leads still show which ad they came from. Connect ads to add campaign names, spend and cost per lead.
        </Empty>
      )}
      <Dialog open={connecting} onOpenChange={setConnecting} title="Connect Meta ads">
        <MarketingForm onDone={() => setConnecting(false)} optInField={marketing?.opt_in_field} pageId={marketing?.page_id} />
      </Dialog>
    </Panel>
  );
}

function MarketingForm({ onDone, optInField, pageId }: { onDone: () => void; optInField?: string; pageId?: string | null }) {
  const [token, setToken] = useState("");
  const [page, setPage] = useState(pageId ?? "");
  const [optIn, setOptIn] = useState(optInField ?? "whatsapp_opt_in");
  const connect = useTenantChange({ success: "Meta ads connected", onSuccess: onDone });
  return (
    <form
      className="space-y-4" autoComplete="off"
      onSubmit={(event) => {
        event.preventDefault();
        connect.mutate({
          path: "/integrations/marketing", method: "PUT",
          body: { access_token: token.trim(), page_id: page.trim() || null, opt_in_field: optIn.trim() },
        });
      }}
    >
      <Field label="Access token" hint="It needs the ads_read permission, and leads_retrieval for lead forms.">
        <Input type="password" required minLength={10} autoComplete="off" value={token} onChange={(event) => setToken(event.target.value)} />
      </Field>
      <Field label="Facebook Page ID (optional)" hint="Only for Facebook Lead Forms">
        <Input inputMode="numeric" pattern="\d{5,30}" value={page} onChange={(event) => setPage(event.target.value)} />
      </Field>
      <Field label="Lead form question for WhatsApp consent" hint="A lead can be messaged on WhatsApp only if they answered yes to this question.">
        <Input required maxLength={100} value={optIn} onChange={(event) => setOptIn(event.target.value)} />
      </Field>
      <Button type="submit" disabled={connect.isPending}>Connect ads</Button>
    </form>
  );
}
