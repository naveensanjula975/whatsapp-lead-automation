"use client";

import { Button } from "@/components/ui/button";

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="mx-auto max-w-lg px-6 py-24">
      <h1 className="text-2xl font-semibold">This page stopped working</h1>
      <p className="mt-2 text-muted-foreground">
        Your data is safe. Load the page again, and contact support if it keeps happening.
      </p>
      {error.digest && <p className="mt-2 text-sm text-muted-foreground">Reference: {error.digest}</p>}
      <Button className="mt-6" onClick={reset}>
        Load again
      </Button>
    </main>
  );
}
