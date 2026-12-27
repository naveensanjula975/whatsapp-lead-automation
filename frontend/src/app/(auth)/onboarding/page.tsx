"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Guard } from "@/components/app/guard";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/form";
import { api } from "@/lib/api";
import { CURRENCIES, INDUSTRIES, timezones } from "@/lib/options";
import { useSession } from "@/lib/session";
import type { Business } from "@/lib/types";

const schema = z.object({
  name: z.string().trim().min(2, "Enter the business name").max(120),
  industry: z.string(),
  timezone: z.string(),
  currency: z.string(),
});

function CreateBusiness() {
  const router = useRouter();
  const { refresh, selectBusiness } = useSession();
  const { register, handleSubmit, setError, watch, formState } = useForm({
    resolver: zodResolver(schema),
    defaultValues: { name: "", industry: "retail", timezone: "Asia/Colombo", currency: "LKR" },
  });
  const { errors, isSubmitting } = formState;

  const submit = handleSubmit(async (values) => {
    try {
      const business = await api<Business>("/businesses", { method: "POST", body: values });
      selectBusiness(business.id);
      await refresh();
      router.replace("/app");
    } catch (error) {
      setError("root", { message: error instanceof Error ? error.message : "The business was not created" });
    }
  });

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <h1 className="text-2xl font-semibold">Create a business</h1>
      <p className="text-muted-foreground">
        Joining a team that already uses LeadFlow AI? Ask them for an invitation link instead.
      </p>
      {errors.root && <p role="alert" className="text-sm text-danger">{errors.root.message}</p>}
      <Field label="Business name" error={errors.name?.message}>
        <Input autoComplete="organization" {...register("name")} />
      </Field>
      <Field
        label="Industry"
        hint={
          watch("industry") === "healthcare"
            ? "The AI will pass every health question to a person until our privacy and compliance review is done."
            : undefined
        }
      >
        <Select {...register("industry")}>
          {INDUSTRIES.map(([value, text]) => (
            <option key={value} value={value}>{text}</option>
          ))}
        </Select>
      </Field>
      <Field label="Timezone">
        <Select {...register("timezone")}>
          {timezones().map((zone) => (
            <option key={zone}>{zone}</option>
          ))}
        </Select>
      </Field>
      <Field label="Currency">
        <Select {...register("currency")}>
          {CURRENCIES.map((code) => (
            <option key={code}>{code}</option>
          ))}
        </Select>
      </Field>
      <Button type="submit" className="w-full" disabled={isSubmitting}>Create business</Button>
    </form>
  );
}

export default function OnboardingPage() {
  return (
    <Guard needs="verified">
      <CreateBusiness />
    </Guard>
  );
}
