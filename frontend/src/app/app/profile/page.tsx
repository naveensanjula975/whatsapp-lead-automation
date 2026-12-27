"use client";

import { useMutation } from "@tanstack/react-query";
import { updateProfile } from "firebase/auth";
import { useTheme } from "next-themes";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { PageHeader, Panel } from "@/components/ui/display";
import { Field, Input, Select } from "@/components/ui/form";
import { Confirm } from "@/components/ui/overlay";
import { api } from "@/lib/api";
import { authMessage, requestPasswordReset } from "@/lib/auth";
import { label } from "@/lib/format";
import { useBusiness, useSession } from "@/lib/session";

export default function ProfilePage() {
  const { user, session, refresh, signOut } = useSession();
  const business = useBusiness();
  const { theme, setTheme } = useTheme();
  const [name, setName] = useState(session?.user.name ?? "");
  const usesPassword = user?.providerData.some((provider) => provider.providerId === "password");

  const save = useMutation({
    mutationFn: async () => {
      if (user) await updateProfile(user, { displayName: name.trim() });
      await refresh();
    },
    onSuccess: () => toast.success("Profile saved"),
    onError: () => toast.error("Your profile was not saved. Try again."),
  });
  const revoke = useMutation({
    mutationFn: () => api("/auth/revoke-sessions", { method: "POST" }),
    onSuccess: () => signOut(),
    onError: (error) => toast.error(error.message),
  });

  async function resetPassword() {
    if (!user?.email) return;
    try {
      await requestPasswordReset(user.email);
      toast.success("Reset link sent to your email");
    } catch (error) {
      toast.error(authMessage(error));
    }
  }

  return (
    <>
      <PageHeader title="Profile" />
      <div className="max-w-2xl space-y-6">
        <Panel title="About you">
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              save.mutate();
            }}
          >
            <Field label="Name"><Input required maxLength={120} autoComplete="name" value={name} onChange={(event) => setName(event.target.value)} /></Field>
            <Field label="Email"><Input readOnly value={session?.user.email ?? ""} /></Field>
            <p className="text-sm text-muted-foreground">Your role at {business.name} is {label(business.role).toLowerCase()}.</p>
            <Button type="submit" disabled={save.isPending || !name.trim()}>Save profile</Button>
          </form>
        </Panel>
        <Panel title="Appearance">
          <Field label="Theme" className="max-w-xs">
            <Select value={theme} onChange={(event) => setTheme(event.target.value)}>
              <option value="system">Match my device</option>
              <option value="light">Light</option>
              <option value="dark">Dark</option>
            </Select>
          </Field>
        </Panel>
        <Panel title="Security">
          <div className="flex flex-wrap gap-2">
            {usesPassword && <Button variant="outline" onClick={() => void resetPassword()}>Send password reset link</Button>}
            <Confirm
              title="Sign out everywhere?" description="Every device, including this one, must sign in again." action="Sign out everywhere"
              onConfirm={() => revoke.mutate()}
            >
              <Button variant="danger" disabled={revoke.isPending}>Sign out everywhere</Button>
            </Confirm>
          </div>
        </Panel>
      </div>
    </>
  );
}
