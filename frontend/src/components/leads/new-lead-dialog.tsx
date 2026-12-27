"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { ApiError } from "@/lib/api";
import { useBusinessProfile, useTenantChange } from "@/lib/data";
import { parseMoney } from "@/lib/format";
import type { Lead } from "@/lib/types";

const schema = z
  .object({
    name: z.string().trim().min(1, "Enter the customer's name").max(120),
    phone: z.string().trim().regex(/^\+?[\d\s()-]{7,25}$/, "Enter the number with its country code, such as +94 77 123 4567"),
    email: z.union([z.literal(""), z.email("Enter a valid email address")]),
    value: z.string().refine((text) => !text || parseMoney(text) !== null, "Enter an amount, such as 2500 or 2500.50"),
    tags: z.string(),
    opt_in: z.boolean(),
    opt_in_source: z.string().trim().max(200),
  })
  .refine((data) => !data.opt_in || data.opt_in_source.length > 0, {
    path: ["opt_in_source"], message: "Record where and how the customer agreed",
  });

const EMPTY = { name: "", phone: "", email: "", value: "", tags: "", opt_in: false, opt_in_source: "" };

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function NewLeadDialog({ open, onOpenChange }: Props) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Add lead">
      <LeadForm onDone={() => onOpenChange(false)} />
    </Dialog>
  );
}

function LeadForm({ onDone }: { onDone: () => void }) {
  const currency = useBusinessProfile().data?.currency ?? "";
  const { register, handleSubmit, control, formState } = useForm({ resolver: zodResolver(schema), defaultValues: EMPTY });
  const { errors } = formState;
  const optedIn = useWatch({ control, name: "opt_in" });
  const create = useTenantChange<Lead>({ success: "Lead added", onSuccess: onDone });
  const duplicate = create.error instanceof ApiError && create.error.code === "duplicate_customer"
    ? (create.error.details as { customer_id: string }).customer_id
    : null;

  const submit = handleSubmit((data) =>
    create.mutate({
      path: "/leads", method: "POST",
      body: {
        name: data.name, phone: data.phone, email: data.email || null,
        estimated_value_minor: data.value ? parseMoney(data.value) : null,
        tags: data.tags.split(",").map((tag) => tag.trim()).filter(Boolean),
        whatsapp_opt_in: data.opt_in, opt_in_source: data.opt_in ? data.opt_in_source : null,
      },
    }),
  );

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      {duplicate && (
        <p role="alert" className="rounded-md bg-person-soft p-3 text-sm text-person-ink">
          A customer with this phone number already exists.{" "}
          <Link href={`/app/customers?id=${duplicate}`} className="underline">Open that customer</Link>
        </p>
      )}
      <Field label="Name" error={errors.name?.message}><Input {...register("name")} /></Field>
      <Field label="Phone number" hint="Include the country code" error={errors.phone?.message}>
        <Input type="tel" {...register("phone")} />
      </Field>
      <Field label="Email (optional)" error={errors.email?.message}><Input type="email" {...register("email")} /></Field>
      <Field label={`Estimated value in ${currency} (optional)`} error={errors.value?.message}>
        <Input inputMode="decimal" {...register("value")} />
      </Field>
      <Field label="Tags (optional)" hint="Separate tags with commas"><Input {...register("tags")} /></Field>
      <label className="flex items-start gap-3 text-sm">
        <input type="checkbox" className="mt-0.5 size-5 accent-[var(--primary)]" {...register("opt_in")} />
        This customer agreed to receive WhatsApp messages from this business
      </label>
      {optedIn && (
        <Field label="Where and how they agreed" hint="For example: signed the form in the shop on 3 March" error={errors.opt_in_source?.message}>
          <Input {...register("opt_in_source")} />
        </Field>
      )}
      <Button type="submit" disabled={create.isPending}>Add lead</Button>
    </form>
  );
}
