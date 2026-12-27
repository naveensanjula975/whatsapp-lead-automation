"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { ErrorState, Loading } from "@/components/ui/display";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

const KEY = "leadflow.invite";

/** The token arrives in the URL fragment, which browsers never send to a server. */
function readToken() {
  if (typeof window === "undefined") return null;
  const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
  if (token) sessionStorage.setItem(KEY, token);
  return token ?? sessionStorage.getItem(KEY);
}

export default function InvitePage() {
  const { user, session, error, refresh, selectBusiness, signOut } = useSession();
  const router = useRouter();
  const [token, setToken] = useState<string | null>();

  useEffect(() => {
    // Deferred so that the first browser render matches the server's.
    const timer = setTimeout(() => {
      setToken(readToken());
      window.history.replaceState(null, "", "/invite");
    });
    return () => clearTimeout(timer);
  }, []);

  const accept = useMutation({
    mutationFn: () => api<{ business_id: string }>("/invitations/accept", { method: "POST", body: { token } }),
    onSuccess: async (membership) => {
      sessionStorage.removeItem(KEY);
      selectBusiness(membership.business_id);
      await refresh();
      router.replace("/app");
    },
  });

  if (token === undefined || user === undefined) return <Loading rows={2} />;
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-semibold">Join a team</h1>
      {!token ? (
        <p>This link is incomplete. Copy the whole invitation link and open it again.</p>
      ) : !user ? (
        <>
          <p>Sign in, or create an account, with the email address that was invited.</p>
          <div className="flex gap-2">
            <Button asChild><Link href="/login?next=/invite">Sign in</Link></Button>
            <Button asChild variant="outline"><Link href="/register">Create account</Link></Button>
          </div>
        </>
      ) : error ? (
        <ErrorState error={error} onRetry={() => void refresh()} />
      ) : !session ? (
        <Loading rows={2} />
      ) : !session.email_verified ? (
        <>
          <p>Verify your email address first, so we know the invitation is yours.</p>
          <Button asChild><Link href="/verify-email">Verify email</Link></Button>
        </>
      ) : (
        <>
          <p>You are signed in as <strong>{session.user.email}</strong>.</p>
          {accept.error && <ErrorState error={accept.error} />}
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => accept.mutate()} disabled={accept.isPending}>Join team</Button>
            <Button variant="outline" onClick={() => void signOut()}>Use another account</Button>
          </div>
        </>
      )}
    </div>
  );
}
