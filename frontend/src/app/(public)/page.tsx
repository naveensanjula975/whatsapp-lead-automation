import Link from "next/link";

import { HandoverDemo } from "@/components/marketing/handover-demo";
import { Button } from "@/components/ui/button";

const STEPS = [
  ["A customer writes to you", "They tap the WhatsApp button on your Facebook or Instagram ad and send a message."],
  ["The AI answers from your facts", "It reads your products, stock, delivery charges and policies, then replies in the customer's language."],
  ["You see how ready they are", "Each lead gets a score from rules you control, and moves through your pipeline as the conversation goes on."],
  ["A person closes the sale", "Complaints, special requests and low-confidence answers go to your team, with the whole conversation in view."],
] as const;

const LIMITS = [
  ["It will not guess a price", "Any amount in a reply is checked against your catalogue before it is sent. If it does not match, a person takes over."],
  ["It will not talk over you", "Once someone on your team takes a conversation, automated replies stop until you resume them."],
  ["It will not chase people", "Follow-ups stop when the customer replies, buys or asks you to stop. There is no bulk messaging."],
] as const;

export default function LandingPage() {
  return (
    <>
      <section className="mx-auto grid max-w-6xl items-center gap-12 px-6 py-12 lg:grid-cols-[1.1fr_1fr] lg:py-20">
        <div>
          <h1 className="font-display text-5xl leading-[1.02] font-bold text-balance sm:text-7xl">
            Your ads bring the messages. Now someone answers them.
          </h1>
          <p className="mt-6 max-w-[55ch] text-lg text-muted-foreground">
            LeadFlow AI replies to WhatsApp enquiries in Sinhala, Tamil and English, using your own prices and stock.
            When a customer needs a person, it stops and calls you.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button asChild size="lg">
              <Link href="/register">Create account</Link>
            </Button>
            <Button asChild size="lg" variant="outline">
              <Link href="/features">See features</Link>
            </Button>
          </div>
        </div>
        <HandoverDemo />
      </section>

      <section className="border-y bg-surface">
        <div className="mx-auto max-w-6xl px-6 py-16">
          <h2 className="font-display text-4xl font-bold">From the ad to the order</h2>
          <ol className="mt-10 grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map(([title, text], index) => (
              <li key={title}>
                <span aria-hidden className="font-display text-3xl font-bold text-ai">{index + 1}</span>
                <h3 className="mt-2 font-semibold">{title}</h3>
                <p className="mt-1 text-muted-foreground">{text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="mx-auto grid max-w-6xl gap-10 px-6 py-16 lg:grid-cols-[1fr_2fr]">
        <h2 className="font-display text-4xl font-bold text-balance">What it will not do</h2>
        <dl className="divide-y">
          {LIMITS.map(([title, text]) => (
            <div key={title} className="grid gap-1 py-5 first:pt-0 sm:grid-cols-[1fr_1.6fr] sm:gap-6">
              <dt className="font-semibold">{title}</dt>
              <dd className="text-muted-foreground">{text}</dd>
            </div>
          ))}
        </dl>
      </section>
    </>
  );
}
