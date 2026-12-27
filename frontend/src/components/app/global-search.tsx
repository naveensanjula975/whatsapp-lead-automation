"use client";

import { Search } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { useTenant } from "@/lib/data";
import { label } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import { useBusiness } from "@/lib/session";
import type { Conversation, Customer, Lead, Page, Product } from "@/lib/types";

interface Result {
  id: string;
  href: string;
  title: string;
  detail: string;
}

/** Opens with Ctrl+K or Command+K. */
export function GlobalSearch() {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((current) => !current);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <>
      <Button
        variant="outline" onClick={() => setOpen(true)} aria-label="Search" aria-keyshortcuts="Control+K Meta+K"
        className="w-10 justify-center px-0 font-normal text-muted-foreground sm:w-64 sm:justify-start sm:px-3"
      >
        <Search /> <span className="hidden sm:inline">Search</span>
      </Button>
      <Dialog open={open} onOpenChange={setOpen} title="Search">
        <SearchPanel onSelect={() => setOpen(false)} />
      </Dialog>
    </>
  );
}

function SearchPanel({ onSelect }: { onSelect: () => void }) {
  const { can } = useBusiness();
  const [text, setText] = useState("");
  const search = useDebounced(text.trim());
  const query = { search, limit: 5 };
  const ready = search.length >= 2;

  const conversations = useTenant<Page<Conversation>>("/conversations", query, { enabled: ready });
  const leads = useTenant<Page<Lead>>("/leads", query, { enabled: ready });
  const customers = useTenant<Page<Customer>>("/customers", query, { enabled: ready });
  const products = useTenant<Page<Product>>("/products", query, { enabled: ready && can("catalog:read") });

  const groups: { title: string; results: Result[] }[] = [
    {
      title: "Conversations",
      results: (conversations.data?.items ?? []).map((c) => ({
        id: c.id, href: `/app/conversations?id=${c.id}`, title: c.customer_name || "Unknown customer",
        detail: c.last_message_text,
      })),
    },
    {
      title: "Leads",
      results: (leads.data?.items ?? []).map((l) => ({
        id: l.id, href: `/app/leads?id=${l.id}`, title: l.name || "Unnamed lead", detail: label(l.status),
      })),
    },
    {
      title: "Customers",
      results: (customers.data?.items ?? []).map((c) => ({
        id: c.id, href: `/app/customers?id=${c.id}`, title: c.name || "Unnamed customer", detail: c.phone ?? "",
      })),
    },
    {
      title: "Products",
      results: (products.data?.items ?? []).map((p) => ({
        id: p.id, href: `/app/products?id=${p.id}`, title: p.name, detail: p.category,
      })),
    },
  ].filter((group) => group.results.length > 0);

  const loading = ready && [conversations, leads, customers, products].some((q) => q.isFetching);
  const failed = [conversations, leads, customers, products].some((q) => q.error);

  return (
    <div>
      <Input
        autoFocus type="search" value={text} onChange={(event) => setText(event.target.value)}
        aria-label="Search customers, leads, conversations and products" placeholder="Name, phone number or product"
      />
      <div className="mt-4 max-h-96 space-y-4 overflow-y-auto" aria-live="polite" aria-busy={loading}>
        {!ready && <p className="text-sm text-muted-foreground">Type at least two characters.</p>}
        {ready && !loading && !groups.length && (
          <p className="text-sm text-muted-foreground">
            {failed ? "Search is not available right now. Try again." : `Nothing starts with “${search}”.`}
          </p>
        )}
        {ready &&
          groups.map((group) => (
            <section key={group.title}>
              <h3 className="mb-1 text-sm font-medium text-muted-foreground">{group.title}</h3>
              <ul>
                {group.results.map((result) => (
                  <li key={result.id}>
                    <Link href={result.href} onClick={onSelect} className="block rounded-md px-3 py-2 hover:bg-muted">
                      <span className="block truncate text-sm font-medium">{result.title}</span>
                      <span className="block truncate text-sm text-muted-foreground">{result.detail}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ))}
      </div>
    </div>
  );
}
