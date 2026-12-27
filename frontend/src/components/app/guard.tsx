"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { ErrorState, Loading } from "@/components/ui/display";
import { useSession } from "@/lib/session";

/** What a page needs. This only decides what to show: the backend checks every request itself. */
type Needs = "account" | "verified" | "business" | "super_admin";

export function Guard({ needs, children }: { needs: Needs; children: ReactNode }) {
  const { user, session, error, business, refresh, signOut } = useSession();
  const router = useRouter();
  const pathname = usePathname();

  let redirect: string | null = null;
  if (user === null) redirect = `/login?next=${encodeURIComponent(pathname)}`;
  else if (session) {
    if (needs !== "account" && !session.email_verified) redirect = "/verify-email";
    else if (needs === "business" && !business) redirect = session.is_super_admin ? "/admin" : "/onboarding";
    else if (needs === "super_admin" && !session.is_super_admin) redirect = "/app";
  }

  useEffect(() => {
    if (redirect) router.replace(redirect);
  }, [redirect, router]);

  if (session && !redirect) return children;
  return (
    <main className="mx-auto max-w-xl px-6 py-16">
      {error && !redirect ? (
        <div className="space-y-4">
          <ErrorState error={error} onRetry={() => void refresh()} />
          <Button variant="outline" onClick={() => void signOut()}>
            Sign out
          </Button>
        </div>
      ) : (
        <Loading rows={3} />
      )}
    </main>
  );
}
