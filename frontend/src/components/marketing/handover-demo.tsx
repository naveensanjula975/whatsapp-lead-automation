"use client";

import { Bot, UserRound } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface Line {
  from: "customer" | "ai" | "person";
  text: string;
  lang?: string;
}

const START: Line[] = [
  { from: "customer", text: "මේ batik dress එක කීයද?", lang: "si" },
  { from: "ai", text: "Batik Dress එක LKR 8,091.00 යි. S, M සහ L size තියෙනවා.", lang: "si" },
  { from: "customer", text: "Can you hold one in M until Friday?" },
];
const AFTER: Line[] = [
  { from: "person", text: "Hi, this is Dilini from the shop. I have put one aside for you until Friday." },
];

const NAMES = { customer: "Customer", ai: "AI", person: "Dilini" };

/** The page's one demonstration: pressing the button does here what it does in the inbox. */
export function HandoverDemo() {
  const [taken, setTaken] = useState(false);
  const lines = taken ? [...START, ...AFTER] : START;
  return (
    <figure className="rounded-lg border bg-surface">
      <div
        className={cn(
          "flex flex-wrap items-center justify-between gap-3 rounded-t-lg border-b-4 px-5 py-4 transition-colors",
          taken ? "border-person bg-person-soft" : "border-ai bg-ai-soft",
        )}
      >
        <p className="flex items-center gap-2 font-semibold" aria-live="polite">
          {taken ? <UserRound aria-hidden className="size-5" /> : <Bot aria-hidden className="size-5" />}
          {taken ? "You are answering. The AI is silent." : "The AI is answering"}
        </p>
        <Button variant={taken ? "outline" : "person"} onClick={() => setTaken(!taken)}>
          {taken ? "Resume AI" : "Take over"}
        </Button>
      </div>
      <ol className="min-h-80 space-y-4 p-5">
        {lines.map((line) => (
          <li key={line.text} className={cn("max-w-[85%]", line.from !== "customer" && "ml-auto")}>
            <p className={cn("mb-1 text-xs text-muted-foreground", line.from !== "customer" && "text-right")}>
              {NAMES[line.from]}
            </p>
            <p
              lang={line.lang}
              className={cn(
                "rounded-lg px-4 py-2.5",
                line.from === "customer" && "bg-muted",
                line.from === "ai" && "border-r-4 border-ai bg-ai-soft",
                line.from === "person" && "border-r-4 border-person bg-person-soft",
              )}
            >
              {line.text}
            </p>
          </li>
        ))}
      </ol>
      <figcaption className="border-t px-5 py-3 text-sm text-muted-foreground">
        An example conversation with an invented shop.
      </figcaption>
    </figure>
  );
}
