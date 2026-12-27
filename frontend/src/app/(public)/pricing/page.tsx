import type { Metadata } from "next";
import Link from "next/link";

import { PlansTable } from "@/components/plans-table";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = { title: "Pricing" };

export default function PricingPage() {
  return (
    <div className="mx-auto max-w-6xl px-6 py-12">
      <h1 className="font-display text-5xl font-bold sm:text-6xl">Plans</h1>
      <p className="mt-4 mb-10 max-w-prose text-lg text-muted-foreground">
        Prices are not published yet. New businesses start on a trial of the Starter plan, with no payment details.
        Meta charges separately for some WhatsApp messages.
      </p>
      <PlansTable />
      <Button asChild size="lg" className="mt-8">
        <Link href="/register">Create account</Link>
      </Button>
    </div>
  );
}
