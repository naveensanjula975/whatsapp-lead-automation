import type { Metadata } from "next";

export const metadata: Metadata = { title: "Features" };

const GROUPS: { title: string; items: [string, string][] }[] = [
  {
    title: "Answering customers",
    items: [
      ["Shared inbox", "Your whole team works from one WhatsApp number, with notes, assignment and delivery status."],
      ["Three ways to reply", "Let the AI answer, let it draft for you to send, or write every reply yourself."],
      ["Knowledge base", "Add text, FAQs, PDFs, CSV files or pages from your website. The AI answers only from what you add."],
      ["Quick replies and templates", "Save common answers, and send templates that Meta has approved after the 24-hour window closes."],
    ],
  },
  {
    title: "Turning enquiries into orders",
    items: [
      ["Lead pipeline", "Leads are created for you, scored by your rules and shown on a board or in a table."],
      ["Follow-ups that stop", "Send a reminder after two hours or three days. It is cancelled as soon as the customer replies."],
      ["Workflow builder", "Connect triggers, conditions and actions on a canvas. Drafts never affect the live version."],
      ["Products and orders", "Prices, sizes, colours and stock live in one catalogue, so quotes and orders always agree."],
    ],
  },
  {
    title: "Knowing what works",
    items: [
      ["Ad attribution", "See which campaign brought each lead and what it earned. Figures that Meta has not supplied are marked unavailable."],
      ["Team performance", "Compare response times and conversions, and export any report as a CSV file."],
    ],
  },
  {
    title: "Looking after customer data",
    items: [
      ["Consent on record", "Opt-ins and opt-outs are stored with their source, and checked again before every message."],
      ["Export and erase", "Give a customer their data, or delete it permanently, from their profile."],
      ["Roles", "Owners, managers, sales agents and support agents each see only what they need."],
    ],
  },
];

export default function FeaturesPage() {
  return (
    <div className="mx-auto max-w-6xl px-6 py-12">
      <h1 className="font-display text-5xl font-bold sm:text-6xl">Features</h1>
      {GROUPS.map((group) => (
        <section key={group.title} className="mt-12 grid gap-6 border-t pt-8 lg:grid-cols-[1fr_3fr]">
          <h2 className="text-xl font-semibold text-balance">{group.title}</h2>
          <dl className="grid gap-x-10 gap-y-6 sm:grid-cols-2">
            {group.items.map(([title, text]) => (
              <div key={title}>
                <dt className="font-semibold">{title}</dt>
                <dd className="mt-1 text-muted-foreground">{text}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
    </div>
  );
}
