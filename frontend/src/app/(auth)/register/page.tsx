"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { GoogleButton } from "@/components/auth/google-button";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { authMessage, register as createAccount } from "@/lib/auth";
import { useSession } from "@/lib/session";

const schema = z.object({
  name: z.string().trim().min(1, "Enter your name").max(120),
  email: z.email("Enter an email address, such as you@example.com"),
  password: z.string().min(10, "Use at least 10 characters"),
});

export default function RegisterPage() {
  const router = useRouter();
  const { user } = useSession();
  const { register, handleSubmit, setError, formState } = useForm({
    resolver: zodResolver(schema), defaultValues: { name: "", email: "", password: "" },
  });
  const { errors, isSubmitting } = formState;

  // The dashboard sends people on to email verification or business creation when they need it.
  useEffect(() => {
    if (user) router.replace(sessionStorage.getItem("leadflow.invite") ? "/invite" : "/app");
  }, [user, router]);

  const submit = handleSubmit(async ({ name, email, password }) => {
    try {
      await createAccount(name, email, password);
    } catch (error) {
      setError("root", { message: authMessage(error) });
    }
  });

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Create account</h1>
      <form onSubmit={submit} noValidate className="space-y-4">
        {errors.root && <p role="alert" className="rounded-md bg-danger-soft p-3 text-sm text-danger">{errors.root.message}</p>}
        <Field label="Your name" error={errors.name?.message}>
          <Input autoComplete="name" {...register("name")} />
        </Field>
        <Field label="Email" error={errors.email?.message}>
          <Input type="email" autoComplete="email" {...register("email")} />
        </Field>
        <Field label="Password" hint="At least 10 characters" error={errors.password?.message}>
          <Input type="password" autoComplete="new-password" {...register("password")} />
        </Field>
        <Button type="submit" className="w-full" disabled={isSubmitting}>Create account</Button>
      </form>
      <GoogleButton onError={(message) => setError("root", { message })} />
      <p className="text-sm">
        Already have an account? <Link href="/login" className="text-primary underline underline-offset-4">Sign in</Link>
      </p>
    </div>
  );
}
