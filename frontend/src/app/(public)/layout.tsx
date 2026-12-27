import Link from "next/link";
import type { ReactNode } from "react";

import { ThemeToggle } from "@/components/app/theme-toggle";
import { Button } from "@/components/ui/button";

export default function PublicLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="mx-auto flex w-full max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-6 py-4">
        <Link href="/" className="font-display text-2xl font-bold">
          LeadFlow AI
        </Link>
        <nav aria-label="Main" className="flex flex-1 gap-5 text-sm">
          <Link href="/features" className="py-2 hover:underline">Features</Link>
          <Link href="/pricing" className="py-2 hover:underline">Pricing</Link>
        </nav>
        <ThemeToggle />
        <Button asChild variant="ghost">
          <Link href="/login">Sign in</Link>
        </Button>
        <Button asChild>
          <Link href="/register">Create account</Link>
        </Button>
      </header>
      <main className="flex-1">{children}</main>
      <footer className="border-t">
        <div className="mx-auto flex max-w-6xl flex-wrap gap-6 px-6 py-8 text-sm text-muted-foreground">
          <p className="flex-1">LeadFlow AI works with the official WhatsApp Business Platform. It is not made by Meta.</p>
          <Link href="/privacy" className="hover:underline">Privacy</Link>
          <Link href="/terms" className="hover:underline">Terms</Link>
        </div>
      </footer>
    </div>
  );
}
