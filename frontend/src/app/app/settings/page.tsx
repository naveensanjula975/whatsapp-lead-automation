"use client";

import { Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { Button } from "@/components/ui/button";
import { Await, Empty, PageHeader } from "@/components/ui/display";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlay";
import { memberName, useBusinessProfile, useMembers, useTenantChange, useTenantPages } from "@/lib/data";
import { dateTime, label } from "@/lib/format";
import { CURRENCIES, DAYS, INDUSTRIES, timezones } from "@/lib/options";
import { useBusiness } from "@/lib/session";
import type { Business, OpeningInterval } from "@/lib/types";

export default function SettingsPage() {
  const query = useBusinessProfile();
  return (
    <>
      <PageHeader title="Business settings" description="The AI uses your hours, delivery details and policies when it answers customers." />
      <Await query={query}>
        {(business) => (
          <Tabs defaultValue="profile">
            <TabsList aria-label="Settings" className="mb-6">
              <TabsTrigger value="profile">Profile</TabsTrigger>
              <TabsTrigger value="hours">Opening hours</TabsTrigger>
              <TabsTrigger value="policies">Delivery and payment</TabsTrigger>
              <TabsTrigger value="messaging">Messaging</TabsTrigger>
              <TabsTrigger value="privacy">Privacy</TabsTrigger>
              <TabsTrigger value="activity">Activity log</TabsTrigger>
            </TabsList>
            <TabsContent value="profile"><ProfileForm business={business} /></TabsContent>
            <TabsContent value="hours"><HoursForm business={business} /></TabsContent>
            <TabsContent value="policies"><PolicyForm business={business} /></TabsContent>
            <TabsContent value="messaging"><MessagingForm business={business} /></TabsContent>
            <TabsContent value="privacy"><PrivacyForm business={business} /></TabsContent>
            <TabsContent value="activity"><ActivityLog timezone={business.timezone} /></TabsContent>
          </Tabs>
        )}
      </Await>
    </>
  );
}

function SettingsForm({ body, disabled, children }: { body: () => object; disabled?: boolean; children: ReactNode }) {
  const save = useTenantChange<Business>({ success: "Settings saved" });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate({ path: "", method: "PATCH", body: body() });
  }
  return (
    <form onSubmit={submit} className="max-w-2xl space-y-4">
      {children}
      <Button type="submit" disabled={save.isPending || disabled}>Save settings</Button>
    </form>
  );
}

const lines = (text: string) => text.split("\n").map((line) => line.trim()).filter(Boolean);

function ProfileForm({ business }: { business: Business }) {
  const { name, industry, description, timezone, currency } = business;
  const [form, setForm] = useState({ name, industry, description, timezone, currency });
  const [contact, setContact] = useState(business.contact);
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  const contactField = (key: keyof typeof contact) => ({
    value: contact[key] ?? "", onChange: (event: { target: { value: string } }) => setContact({ ...contact, [key]: event.target.value || null }),
  });
  return (
    <SettingsForm body={() => ({ ...form, contact })}>
      <Field label="Business name"><Input required minLength={2} maxLength={120} value={form.name} onChange={(e) => set({ name: e.target.value })} /></Field>
      <Field label="Industry">
        <Select value={form.industry} onChange={(e) => set({ industry: e.target.value })}>
          {INDUSTRIES.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
        </Select>
      </Field>
      <Field label="Description" hint="One or two sentences about what you sell">
        <Textarea maxLength={2000} value={form.description} onChange={(e) => set({ description: e.target.value })} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Timezone" hint="Used for reports and opening hours">
          <Select value={form.timezone} onChange={(e) => set({ timezone: e.target.value })}>
            {timezones().map((zone) => <option key={zone}>{zone}</option>)}
          </Select>
        </Field>
        <Field label="Currency" hint="Existing products and orders keep their amounts">
          <Select value={form.currency} onChange={(e) => set({ currency: e.target.value })}>
            {[...new Set([form.currency, ...CURRENCIES])].map((code) => <option key={code}>{code}</option>)}
          </Select>
        </Field>
        <Field label="Phone"><Input type="tel" maxLength={40} {...contactField("phone")} /></Field>
        <Field label="Email"><Input type="email" maxLength={200} {...contactField("email")} /></Field>
      </div>
      <Field label="Website"><Input type="url" maxLength={300} {...contactField("website")} /></Field>
      <Field label="Address"><Textarea maxLength={500} className="min-h-16" {...contactField("address")} /></Field>
    </SettingsForm>
  );
}

function HoursForm({ business }: { business: Business }) {
  const [hours, setHours] = useState<OpeningInterval[]>(business.opening_hours);
  const change = (target: OpeningInterval, update: Partial<OpeningInterval>) =>
    setHours(hours.map((interval) => (interval === target ? { ...interval, ...update } : interval)));
  const invalid = hours.some((interval) => interval.opens >= interval.closes);
  return (
    <SettingsForm body={() => ({ opening_hours: hours })} disabled={invalid}>
      <p className="text-sm text-muted-foreground">
        Times are in {business.timezone}. For hours that pass midnight, end the first day at 23:59 and add the rest to the next day.
      </p>
      <ul className="divide-y">
        {DAYS.map((day, index) => {
          const intervals = hours.filter((interval) => interval.day === index);
          return (
            <li key={day} className="grid gap-2 py-3 sm:grid-cols-[8rem_1fr]">
              <span className="text-sm font-medium">{day}</span>
              <div className="space-y-2">
                {!intervals.length && <p className="text-sm text-muted-foreground">Closed</p>}
                {intervals.map((interval, position) => (
                  <div key={position} className="flex items-center gap-2">
                    <Input type="time" required aria-label={`${day} opens`} className="w-32" value={interval.opens} onChange={(e) => change(interval, { opens: e.target.value })} />
                    <span className="text-sm">to</span>
                    <Input
                      type="time" required aria-label={`${day} closes`} className="w-32" value={interval.closes}
                      aria-invalid={interval.opens >= interval.closes || undefined} onChange={(e) => change(interval, { closes: e.target.value })}
                    />
                    <Button variant="ghost" size="icon" aria-label={`Remove these ${day} hours`} onClick={() => setHours(hours.filter((i) => i !== interval))}><Trash2 /></Button>
                  </div>
                ))}
                {intervals.length < 3 && (
                  <Button variant="ghost" size="sm" onClick={() => setHours([...hours, { day: index, opens: "09:00", closes: "17:00" }])}>
                    <Plus /> Add hours<span className="sr-only"> for {day}</span>
                  </Button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {invalid && <p role="alert" className="text-sm text-danger">Closing time must be after opening time.</p>}
    </SettingsForm>
  );
}

function PolicyForm({ business }: { business: Business }) {
  const [delivery, setDelivery] = useState(business.delivery_info);
  const [returns, setReturns] = useState(business.return_policy);
  const [payments, setPayments] = useState(business.payment_methods.join("\n"));
  return (
    <SettingsForm body={() => ({ delivery_info: delivery, return_policy: returns, payment_methods: lines(payments) })}>
      <Field label="Delivery" hint="Areas, times and exact charges, such as LKR 400.00 within Colombo">
        <Textarea maxLength={3000} value={delivery} onChange={(e) => setDelivery(e.target.value)} />
      </Field>
      <Field label="Returns and exchanges"><Textarea maxLength={3000} value={returns} onChange={(e) => setReturns(e.target.value)} /></Field>
      <Field label="Payment methods" hint="One on each line"><Textarea value={payments} onChange={(e) => setPayments(e.target.value)} /></Field>
    </SettingsForm>
  );
}

function MessagingForm({ business }: { business: Business }) {
  const [daily, setDaily] = useState(business.messaging.max_automated_per_day);
  const [weekly, setWeekly] = useState(business.messaging.max_marketing_templates_per_week);
  const [replies, setReplies] = useState(business.messaging.quick_replies.join("\n"));
  return (
    <SettingsForm
      body={() => ({
        messaging: { max_automated_per_day: daily, max_marketing_templates_per_week: weekly, quick_replies: lines(replies) },
      })}
    >
      <Field label="Most automation messages to one customer in a day" hint="AI answers to a customer's own questions do not count">
        <Input type="number" required min={0} max={20} value={daily} onChange={(e) => setDaily(Math.trunc(Number(e.target.value)))} />
      </Field>
      <Field label="Most marketing templates to one customer in a week">
        <Input type="number" required min={0} max={7} value={weekly} onChange={(e) => setWeekly(Math.trunc(Number(e.target.value)))} />
      </Field>
      <Field label="Quick replies" hint="One on each line. Your team can insert these while replying.">
        <Textarea className="min-h-40" value={replies} onChange={(e) => setReplies(e.target.value)} />
      </Field>
    </SettingsForm>
  );
}

const PERIODS: [number, string][] = [
  [183, "6 months"], [365, "1 year"], [730, "2 years"], [1095, "3 years"], [1825, "5 years"],
];

function PrivacyForm({ business }: { business: Business }) {
  const { can } = useBusiness();
  const current = business.privacy.delete_inactive_after_days;
  const [days, setDays] = useState(current);
  const [confirmed, setConfirmed] = useState(false);
  const allowed = can("customers:delete");
  // A new or shorter period deletes customers who would otherwise have been kept.
  const deletesMore = days !== null && (current === null || days < current);
  const options = current === null || PERIODS.some(([value]) => value === current)
    ? PERIODS
    : [...PERIODS, [current, `${current} days`] as [number, string]];
  return (
    <SettingsForm
      body={() => ({ privacy: { delete_inactive_after_days: days } })}
      disabled={!allowed || (deletesMore && !confirmed)}
    >
      <Field
        label="Delete inactive customers"
        hint={allowed
          ? "Counted from the last message, note, order change or appointment. Customers with an unfinished order are kept."
          : "Only an owner can change this."}
      >
        <Select
          disabled={!allowed} value={days ?? ""}
          onChange={(e) => { setDays(e.target.value ? Number(e.target.value) : null); setConfirmed(false); }}
        >
          <option value="">Never</option>
          {options.map(([value, text]) => <option key={value} value={value}>After {text}</option>)}
        </Select>
      </Field>
      <p className="text-sm text-muted-foreground">
        This deletes their profile, leads, conversations, messages and files. Orders and reports stay, without personal details.
      </p>
      {allowed && deletesMore && (
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5 size-4" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
          I understand that customers who are already inactive for this long are deleted within a day, and cannot be restored.
        </label>
      )}
    </SettingsForm>
  );
}

interface AuditEntry {
  id: string;
  actor: string;
  action: string;
  created_at: string;
}

function ActivityLog({ timezone }: { timezone: string }) {
  const members = useMembers().data;
  const query = useTenantPages<AuditEntry>("/audit-logs");
  const columns: Column<AuditEntry>[] = [
    { header: "Action", cell: (row) => label(row.action.replaceAll(".", " ")) },
    { header: "By", cell: (row) => (row.actor === "system" ? "System" : memberName(members, row.actor)) },
    { header: "When", cell: (row) => dateTime(row.created_at, timezone) },
  ];
  return (
    <DataTable
      caption="Activity log" columns={columns} rowKey={(row) => row.id} {...pagesProps(query)}
      empty={<Empty title="Nothing recorded yet">Changes to settings, team members and customer data are listed here.</Empty>}
    />
  );
}
