"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Await } from "@/components/ui/display";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { useBusinessProfile, useTenant, useTenantChange } from "@/lib/data";
import { money, parseMoney } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import type { Business, Customer, Order, Page, Product } from "@/lib/types";

interface CartItem {
  product_id: string;
  variant_id: string;
  quantity: number;
}

export function OrderForm({ customerId, onDone }: { customerId: string | null; onDone: (order: Order) => void }) {
  const [picked, setPicked] = useState(customerId);
  return picked ? <CustomerOrder key={picked} customerId={picked} onDone={onDone} /> : <CustomerPicker onPick={setPicked} />;
}

function CustomerPicker({ onPick }: { onPick: (id: string) => void }) {
  const [text, setText] = useState("");
  const search = useDebounced(text.trim());
  const query = useTenant<Page<Customer>>("/customers", { search, limit: 8 });
  return (
    <div className="space-y-4">
      <Field label="Customer" hint="Search by name or phone number">
        <Input type="search" value={text} onChange={(event) => setText(event.target.value)} />
      </Field>
      <Await query={query} rows={3}>
        {({ items }) => (
          <ul className="divide-y">
            {items.map((customer) => (
              <li key={customer.id}>
                <button type="button" onClick={() => onPick(customer.id)} className="w-full rounded px-2 py-2.5 text-left text-sm hover:bg-muted">
                  <span className="block font-medium">{customer.name || "Unnamed customer"}</span>
                  <span className="text-muted-foreground">{customer.phone ?? "Phone number not shared"}</span>
                </button>
              </li>
            ))}
            {!items.length && <li className="text-sm text-muted-foreground">No customers match.</li>}
          </ul>
        )}
      </Await>
    </div>
  );
}

function CustomerOrder({ customerId, onDone }: { customerId: string; onDone: (order: Order) => void }) {
  const customer = useTenant<Customer>(`/customers/${customerId}`);
  const cart = useTenant<{ items: CartItem[] }>(`/customers/${customerId}/cart`);
  const profile = useBusinessProfile();
  return (
    <Await query={profile}>
      {(business) => (
        <Await query={cart}>
          {(saved) => (
            <Await query={customer}>
              {(data) => <OrderDetails customer={data} saved={saved.items} business={business} onDone={onDone} />}
            </Await>
          )}
        </Await>
      )}
    </Await>
  );
}

interface DetailsProps {
  customer: Customer;
  saved: CartItem[];
  business: Business;
  onDone: (order: Order) => void;
}

function OrderDetails({ customer, saved, business, onDone }: DetailsProps) {
  const [items, setItems] = useState(saved);
  const [delivery, setDelivery] = useState({
    recipient: customer.name, phone: customer.phone ?? "", address: "", city: "", notes: "",
  });
  const [fee, setFee] = useState("0");
  const [payment, setPayment] = useState(business.payment_methods[0] ?? "");
  const saveCart = useTenantChange({ success: "Cart saved" });
  const create = useTenantChange<Order>({ success: "Order created", onSuccess: onDone });
  const feeMinor = parseMoney(fee);
  const field = (name: keyof typeof delivery) => ({
    value: delivery[name],
    onChange: (event: { target: { value: string } }) => setDelivery({ ...delivery, [name]: event.target.value }),
  });

  function add(item: CartItem) {
    const same = items.find((i) => i.product_id === item.product_id && i.variant_id === item.variant_id);
    setItems(same ? items.map((i) => (i === same ? { ...i, quantity: i.quantity + item.quantity } : i)) : [...items, item]);
  }

  return (
    <form
      className="space-y-6"
      onSubmit={(event) => {
        event.preventDefault();
        create.mutate({
          path: "/orders", method: "POST",
          body: { customer_id: customer.id, items, delivery, delivery_fee_minor: feeMinor, payment_method: payment },
        });
      }}
    >
      <p className="text-sm">For <strong>{customer.name || customer.phone}</strong></p>
      <section className="space-y-3">
        <h3 className="font-semibold">Items</h3>
        <ul className="divide-y">
          {items.map((item) => (
            <CartLine
              key={`${item.product_id}:${item.variant_id}`} item={item}
              onQuantity={(quantity) => setItems(items.map((i) => (i === item ? { ...i, quantity } : i)))}
              onRemove={() => setItems(items.filter((i) => i !== item))}
            />
          ))}
        </ul>
        <AddItem onAdd={add} />
        <Button
          variant="outline" size="sm" disabled={saveCart.isPending}
          onClick={() => saveCart.mutate({ path: `/customers/${customer.id}/cart`, method: "PUT", body: { items } })}
        >
          Save cart for later
        </Button>
      </section>
      <section className="space-y-4">
        <h3 className="font-semibold">Delivery</h3>
        <Field label="Recipient"><Input required maxLength={120} {...field("recipient")} /></Field>
        <Field label="Phone"><Input type="tel" required minLength={7} maxLength={25} {...field("phone")} /></Field>
        <Field label="Address"><Textarea required minLength={5} maxLength={500} className="min-h-16" {...field("address")} /></Field>
        <Field label="City (optional)"><Input maxLength={80} {...field("city")} /></Field>
        <Field label="Delivery notes (optional)"><Input maxLength={500} {...field("notes")} /></Field>
        <Field label={`Delivery fee (${business.currency})`} error={feeMinor === null ? "Enter an amount, such as 400" : undefined}>
          <Input inputMode="decimal" value={fee} onChange={(event) => setFee(event.target.value)} />
        </Field>
        <Field label="Payment method" hint={business.payment_methods.length ? undefined : "Add your usual methods in Business settings"}>
          <Input list="payment-methods" maxLength={80} value={payment} onChange={(event) => setPayment(event.target.value)} />
        </Field>
        <datalist id="payment-methods">
          {business.payment_methods.map((method) => <option key={method} value={method} />)}
        </datalist>
      </section>
      <p className="text-sm text-muted-foreground">The total uses catalogue prices at the moment you create the order.</p>
      <Button type="submit" disabled={create.isPending || !items.length || feeMinor === null}>Create order</Button>
    </form>
  );
}

const optionName = (variant: Product["variants"][number]) => [variant.size, variant.colour].filter(Boolean).join(", ") || "Standard";

function CartLine({ item, onQuantity, onRemove }: { item: CartItem; onQuantity: (quantity: number) => void; onRemove: () => void }) {
  const { data: product, error } = useTenant<Product>(`/products/${item.product_id}`);
  const variant = product?.variants.find((v) => v.id === item.variant_id);
  const name = error ? "Product no longer available" : product ? product.name : "Loading";
  return (
    <li className="flex items-center gap-2 py-2 text-sm">
      <span className="min-w-0 flex-1">
        <span className="block font-medium">{name}</span>
        {product && variant && (
          <span className="text-muted-foreground">
            {optionName(variant)}, {money(variant.price_minor ?? product.price_minor, product.currency)}
            {product.discount_percent > 0 && `, less ${product.discount_percent}%`}
          </span>
        )}
      </span>
      <Input
        type="number" min={1} max={1000} aria-label={`Quantity of ${name}`} className="w-20" value={item.quantity}
        onChange={(event) => onQuantity(Math.max(1, Math.min(1000, Math.trunc(Number(event.target.value)) || 1)))}
      />
      <Button variant="ghost" size="icon" aria-label={`Remove ${name}`} onClick={onRemove}><Trash2 /></Button>
    </li>
  );
}

function AddItem({ onAdd }: { onAdd: (item: CartItem) => void }) {
  const [text, setText] = useState("");
  const [product, setProduct] = useState<Product | null>(null);
  const search = useDebounced(text.trim());
  const query = useTenant<Page<Product>>("/products", { search, limit: 8 }, { enabled: search.length >= 2 });

  if (product) {
    return (
      <div className="space-y-2 rounded-md border p-3">
        <Field label={`Option for ${product.name}`}>
          <Select
            autoFocus defaultValue=""
            onChange={(event) => {
              onAdd({ product_id: product.id, variant_id: event.target.value, quantity: 1 });
              setProduct(null);
              setText("");
            }}
          >
            <option value="" disabled>Select an option</option>
            {product.variants.map((variant) => (
              <option key={variant.id} value={variant.id} disabled={variant.stock === 0}>
                {optionName(variant)} ({variant.stock ? `${variant.stock} in stock` : "out of stock"})
              </option>
            ))}
          </Select>
        </Field>
        <Button variant="ghost" size="sm" onClick={() => setProduct(null)}>Choose another product</Button>
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <Input type="search" aria-label="Add a product" placeholder="Search for a product to add" value={text} onChange={(e) => setText(e.target.value)} />
      {query.data && search.length >= 2 && (
        <ul className="rounded-md border">
          {query.data.items.map((item) => (
            <li key={item.id}>
              <button type="button" onClick={() => setProduct(item)} className="w-full px-3 py-2 text-left text-sm hover:bg-muted">{item.name}</button>
            </li>
          ))}
          {!query.data.items.length && <li className="px-3 py-2 text-sm text-muted-foreground">No products match.</li>}
        </ul>
      )}
    </div>
  );
}
