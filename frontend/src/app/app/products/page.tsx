"use client";

import { Archive, Package, Plus } from "lucide-react";
import { useState } from "react";

import { ProductForm } from "@/components/catalog/product-form";
import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { Button } from "@/components/ui/button";
import { Await, Badge, Empty, PageHeader } from "@/components/ui/display";
import { Input } from "@/components/ui/form";
import { Confirm, Dialog } from "@/components/ui/overlay";
import { useTenant, useTenantChange, useTenantPages } from "@/lib/data";
import { money } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import { useBusiness } from "@/lib/session";
import type { Product } from "@/lib/types";
import { useRecord } from "@/lib/use-record";

const stockOf = (product: Product) => product.variants.reduce((sum, variant) => sum + variant.stock, 0);

export default function ProductsPage() {
  const { can } = useBusiness();
  const { id, open, close } = useRecord();
  const [adding, setAdding] = useState(false);
  const [text, setText] = useState("");
  const search = useDebounced(text.trim());
  const query = useTenantPages<Product>("/products", { search });

  const columns: Column<Product>[] = [
    {
      header: "Product",
      cell: (row) => (
        <span className="flex items-center gap-3">
          {row.image_urls[0] ? (
            // Product images can come from any host, so the image optimiser cannot be used.
            // eslint-disable-next-line @next/next/no-img-element
            <img src={row.image_urls[0]} alt="" loading="lazy" referrerPolicy="no-referrer" className="size-10 rounded object-cover" />
          ) : (
            <span aria-hidden className="grid size-10 place-items-center rounded bg-muted"><Package className="size-4" /></span>
          )}
          <button type="button" onClick={() => open(row.id)} className="text-left font-medium hover:underline">{row.name}</button>
        </span>
      ),
    },
    { header: "Category", cell: (row) => row.category || "None", secondary: true },
    { header: "Options", cell: (row) => row.variants.length, numeric: true, secondary: true },
    { header: "Price", cell: (row) => money(row.price_minor, row.currency), numeric: true },
    { header: "Discount", cell: (row) => `${row.discount_percent}%`, numeric: true, secondary: true },
    {
      header: "Stock",
      cell: (row) => {
        const stock = stockOf(row);
        return stock ? <span className="tabular-nums">{stock}</span> : <Badge tone="danger">Out of stock</Badge>;
      },
    },
  ];

  return (
    <>
      <PageHeader title="Products" description="The AI quotes prices and stock from this list, and from nowhere else.">
        {can("catalog:write") && <Button onClick={() => setAdding(true)}><Plus /> Add product</Button>}
      </PageHeader>
      <Input
        type="search" aria-label="Search products" placeholder="Name, category or SKU" className="mb-4 max-w-sm"
        value={text} onChange={(event) => setText(event.target.value)}
      />
      <DataTable
        caption="Products" columns={columns} rowKey={(row) => row.id} {...pagesProps(query)}
        empty={
          <Empty icon={Package} title={search ? "No matches" : "No products yet"}>
            {search ? "Try the start of a product name." : "Until you add products, the AI passes every price question to a person."}
          </Empty>
        }
      />
      <Dialog open={adding} onOpenChange={setAdding} title="Add product" variant="side">
        <ProductForm onDone={() => setAdding(false)} />
      </Dialog>
      <Dialog open={Boolean(id)} onOpenChange={(value) => !value && close()} title="Product" variant="side">
        {id && <ProductDetail key={id} id={id} onDone={close} />}
      </Dialog>
    </>
  );
}

function ProductDetail({ id, onDone }: { id: string; onDone: () => void }) {
  const { can } = useBusiness();
  const query = useTenant<Product>(`/products/${id}`);
  const archive = useTenantChange({ success: "Product archived", onSuccess: onDone });
  return (
    <Await query={query}>
      {(product) =>
        can("catalog:write") ? (
          <div className="space-y-6">
            <ProductForm product={product} onDone={onDone} />
            <Confirm
              title={`Archive ${product.name}?`} action="Archive product"
              description="It leaves the catalogue and the AI stops mentioning it. Past orders keep it."
              onConfirm={() => archive.mutate({ path: `/products/${id}`, method: "DELETE" })}
            >
              <Button variant="danger" disabled={archive.isPending}><Archive /> Archive product</Button>
            </Confirm>
          </div>
        ) : (
          <div className="space-y-4">
            <h3 className="text-lg font-semibold">{product.name}</h3>
            <p className="text-sm whitespace-pre-wrap">{product.description || "No description"}</p>
            <ul className="divide-y text-sm">
              {product.variants.map((variant) => (
                <li key={variant.id} className="flex justify-between py-2">
                  <span>{[variant.size, variant.colour].filter(Boolean).join(", ") || "Standard"}</span>
                  <span>{money(variant.price_minor ?? product.price_minor, product.currency)}, {variant.stock} in stock</span>
                </li>
              ))}
            </ul>
            {product.discount_percent > 0 && <p className="text-sm">{product.discount_percent}% discount applies to these prices.</p>}
          </div>
        )
      }
    </Await>
  );
}
