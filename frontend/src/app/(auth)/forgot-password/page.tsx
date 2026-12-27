"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { authMessage, requestPasswordReset } from "@/lib/auth";

const schema = z.object({ email: z.email("Enter an email address, such as you@example.com") });

export default function ForgotPasswordPage() {
  const { register, handleSubmit, setError, formState } = useForm({
    resolver: zodResolver(schema), defaultValues: { email: "" },
  });
  const { errors, isSubmitting, isSubmitSuccessful } = formState;

  const submit = handleSubmit(async ({ email }) => {
    try {
      await requestPasswordReset(email);
    } catch (error) {
      setError("root", { message: authMessage(error) });
    }
  });

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Reset your password</h1>
      {isSubmitSuccessful ? (
        <p role="status">
          If an account uses that address, a reset link is on its way. Check your spam folder if it does not arrive.
        </p>
      ) : (
        <form onSubmit={submit} noValidate className="space-y-4">
          {errors.root && <p role="alert" className="text-sm text-danger">{errors.root.message}</p>}
          <Field label="Email" error={errors.email?.message}>
            <Input type="email" autoComplete="email" {...register("email")} />
          </Field>
          <Button type="submit" className="w-full" disabled={isSubmitting}>Send reset link</Button>
        </form>
      )}
      <Link href="/login" className="text-sm text-primary underline underline-offset-4">Back to sign in</Link>
    </div>
  );
}
