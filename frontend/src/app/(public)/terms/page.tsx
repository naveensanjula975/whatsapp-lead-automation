import type { Metadata } from "next";

import { LegalPlaceholder } from "@/components/marketing/legal-placeholder";

export const metadata: Metadata = { title: "Terms of service" };

export default function TermsPage() {
  return (
    <LegalPlaceholder
      title="Terms of service"
      topics={[
        "What the service provides and its limits, including that AI replies can be wrong",
        "Each business's duty to follow Meta's messaging policies and to have customers' consent",
        "Uses that are not allowed, such as unsolicited bulk messaging and clinical advice",
        "Plans, payment, cancellation and what happens to data afterwards",
        "Liability and governing law",
      ]}
    />
  );
}
