import type { ReactNode } from "react";

export function LegalPlaceholder({ title, topics }: { title: string; topics: ReactNode[] }) {
  return (
    <article className="mx-auto max-w-3xl px-6 py-12">
      <h1 className="font-display text-5xl font-bold">{title}</h1>
      <p className="mt-6 rounded-lg border border-person bg-person-soft p-4 text-person-ink">
        This page is a placeholder and has no legal effect. A qualified lawyer must write the final text before launch.
      </p>
      <h2 className="mt-8 text-xl font-semibold">What the final text needs to cover</h2>
      <ul className="mt-3 list-disc space-y-2 pl-5 text-muted-foreground">
        {topics.map((topic, index) => (
          <li key={index}>{topic}</li>
        ))}
      </ul>
    </article>
  );
}
