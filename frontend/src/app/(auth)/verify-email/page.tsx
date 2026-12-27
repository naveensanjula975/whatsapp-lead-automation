"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { toast } from "sonner";

import { Guard } from "@/components/app/guard";
import { Button } from "@/components/ui/button";
import { authMessage, resendVerification } from "@/lib/auth";
import { useSession } from "@/lib/session";

function VerifyEmail() {
  const { session, refresh, signOut } = useSession();
  const router = useRouter();
  const verified = session?.email_verified;

  useEffect(() => {
    if (verified) router.replace(sessionStorage.getItem("leadflow.invite") ? "/invite" : "/app");
  }, [verified, router]);

  async function resend() {
    try {
      await resendVerification();
      toast.success("Verification email sent");
    } catch (error) {
      toast.error(authMessage(error));
    }
  }

  async function check() {
    await refresh();
    toast.message("Checked. If this page stays open, the link has not been used yet.");
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Check your email</h1>
      <p>
        Open the link we sent to <strong>{session?.user.email}</strong>, then come back here. This protects your
        customers&apos; data.
      </p>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => void check()}>I have opened the link</Button>
        <Button variant="outline" onClick={() => void resend()}>Send it again</Button>
        <Button variant="ghost" onClick={() => void signOut()}>Sign out</Button>
      </div>
    </div>
  );
}

export default function VerifyEmailPage() {
  return (
    <Guard needs="account">
      <VerifyEmail />
    </Guard>
  );
}
