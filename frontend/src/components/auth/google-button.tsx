"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { authMessage, signInWithGoogle } from "@/lib/auth";

export function GoogleButton({ onError }: { onError: (message: string) => void }) {
  const [busy, setBusy] = useState(false);
  async function start() {
    setBusy(true);
    try {
      await signInWithGoogle();
    } catch (error) {
      onError(authMessage(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Button variant="outline" className="w-full" onClick={() => void start()} disabled={busy}>
      Continue with Google
    </Button>
  );
}
