import type { Metadata } from "next";

import { LegalPlaceholder } from "@/components/marketing/legal-placeholder";

export const metadata: Metadata = { title: "Privacy policy" };

export default function PrivacyPage() {
  return (
    <LegalPlaceholder
      title="Privacy policy"
      topics={[
        "Who is responsible for customer data, and the role of each business that uses the service",
        "What is stored: names, phone numbers, messages, orders, consent records and advertisement referrals",
        "Which companies process the data, including Google, Meta and the chosen AI provider",
        "That messages may be sent to an AI provider to prepare replies",
        "How long data is kept, and how people can ask for a copy or for deletion",
        "Which countries the data is stored in",
      ]}
    />
  );
}
