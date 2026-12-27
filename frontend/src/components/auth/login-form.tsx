"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { GoogleButton } from "@/components/auth/google-button";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { authMessage, safeNext, signIn } from "@/lib/auth";
import { useSession } from "@/lib/session";

const schema = z.object({
  email: z.email("Enter an email address, such as you@example.com"),
  password: z.string().min(1, "Enter your password"),
});

export function LoginForm() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const { user } = useSession();
  const { register, handleSubmit, setError, formState } = useForm({
    resolver: zodResolver(schema), defaultValues: { email: "", password: "" },
  });
  const { errors, isSubmitting } = formState;

  useEffect(() => {
    if (user) router.replace(next);
  }, [user, next, router]);

  const submit = handleSubmit(async ({ email, password }) => {
    try {
      await signIn(email, password);
    } catch (error) {
      setError("root", { message: authMessage(error) });
    }
  });

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Sign in</h1>
      <form onSubmit={submit} noValidate className="space-y-4">
        {errors.root && <p role="alert" className="rounded-md bg-danger-soft p-3 text-sm text-danger">{errors.root.message}</p>}
        <Field label="Email" error={errors.email?.message}>
          <Input type="email" autoComplete="email" {...register("email")} />
        </Field>
        <Field label="Password" error={errors.password?.message}>
          <Input type="password" autoComplete="current-password" {...register("password")} />
        </Field>
        <Button type="submit" className="w-full" disabled={isSubmitting}>Sign in</Button>
      </form>
      <GoogleButton onError={(message) => setError("root", { message })} />
      <p className="flex justify-between text-sm">
        <Link href="/forgot-password" className="text-primary underline underline-offset-4">Forgot password</Link>
        <Link href="/register" className="text-primary underline underline-offset-4">Create account</Link>
      </p>
    </div>
  );
}
