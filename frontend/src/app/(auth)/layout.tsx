import Link from "next/link";
import type { ReactNode } from "react";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto flex min-h-dvh w-full max-w-md flex-col px-6 py-8">
      <Link href="/" className="font-display text-2xl font-bold">
        LeadFlow AI
      </Link>
      <main className="flex flex-1 flex-col justify-center py-10">{children}</main>
    </div>
  );
}
