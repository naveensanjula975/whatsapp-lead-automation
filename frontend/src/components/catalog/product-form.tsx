"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, Trash2 } from "lucide-react";
import { useFieldArray, useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/form";
import { useBusinessProfile, useTenantChange } from "@/lib/data";
import { parseMoney } from "@/lib/format";
import type { Product } from "@/lib/types";

const isMoney = (text: string) => parseMoney(text) !== null;
const isWhole = (text: string) => /^\d+$/.test(text.trim());

const schema = z.object({
  name: z.string().trim().min(1, "Enter a name").max(150),
  description: z.string().max(3000),
  category: z.string().trim().max(80),
  price: z.string().refine(isMoney, "Enter a price, such as 2500 or 2500.50"),
  discount: z.string().refine((text) => isWhole(text) && Number(text) <= 100, "Enter a whole number from 0 to 100"),
  images: z.string().refine(
    (text) => splitLines(text).every((line) => /^https:\/\/\S+$/.test(line)), "Each link must start with https://",
  ),
  variants: z
    .array(
      z.object({
        variantId: z.string(),
        size: z.string().trim().max(40),
        colour: z.string().trim().max(40),
        sku: z.string().trim().max(80),
        price: z.string().refine((text) => !text || isMoney(text), "Enter a price, or leave it empty"),
        stock: z.string().refine(isWhole, "Enter a whole number"),
      }),
    )
    .min(1, "Add at least one option"),
});
type Values = z.infer<typeof schema>;

function splitLines(text: string) {
  return text.split("\n").map((line) => line.trim()).filter(Boolean);
}

const NEW_VARIANT = { variantId: "", size: "", colour: "", sku: "", price: "", stock: "0" };

function defaults(product?: Product): Values {
  if (!product) {
    return { name: "", description: "", category: "", price: "", discount: "0", images: "", variants: [NEW_VARIANT] };
  }
  return {
    name: product.name, description: product.description, category: product.category,
    price: (product.price_minor / 100).toFixed(2), discount: String(product.discount_percent),
    images: product.image_urls.join("\n"),
    variants: product.variants.map((v) => ({
      variantId: v.id, size: v.size ?? "", colour: v.colour ?? "", sku: v.sku ?? "",
      price: v.price_minor === null ? "" : (v.price_minor / 100).toFixed(2), stock: String(v.stock),
    })),
  };
}

export function toRequest(values: Values) {
  return {
    name: values.name, description: values.description, category: values.category,
    price_minor: parseMoney(values.price), discount_percent: Number(values.discount), image_urls: splitLines(values.images),
    variants: values.variants.map((v) => ({
      // Keeping the id lets past orders still find the option they were placed for.
      ...(v.variantId ? { id: v.variantId } : {}),
      size: v.size || null, colour: v.colour || null, sku: v.sku || null,
      price_minor: v.price ? parseMoney(v.price) : null, stock: Number(v.stock),
    })),
  };
}

export function ProductForm({ product, onDone }: { product?: Product; onDone: () => void }) {
  const currency = useBusinessProfile().data?.currency ?? "";
  const { register, control, handleSubmit, formState } = useForm<Values>({
    resolver: zodResolver(schema), defaultValues: defaults(product),
  });
  const { errors } = formState;
  const variants = useFieldArray({ control, name: "variants" });
  const save = useTenantChange<Product>({ success: "Product saved", onSuccess: onDone });

  const submit = handleSubmit((values) =>
    save.mutate({
      path: product ? `/products/${product.id}` : "/products", method: product ? "PUT" : "POST", body: toRequest(values),
    }),
  );

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <Field label="Name" error={errors.name?.message}><Input {...register("name")} /></Field>
      <Field label="Category (optional)" error={errors.category?.message}><Input {...register("category")} /></Field>
      <Field label="Description (optional)" hint="The AI uses this text when customers ask about the product.">
        <Textarea {...register("description")} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={`Price (${currency})`} error={errors.price?.message}>
          <Input inputMode="decimal" {...register("price")} />
        </Field>
        <Field label="Discount (%)" error={errors.discount?.message}>
          <Input inputMode="numeric" {...register("discount")} />
        </Field>
      </div>
      <Field label="Image links (optional)" hint="One https:// link on each line" error={errors.images?.message}>
        <Textarea className="min-h-16" {...register("images")} />
      </Field>

      <fieldset className="space-y-3">
        <legend className="mb-1 font-semibold">Options and stock</legend>
        {errors.variants?.root && <p role="alert" className="text-sm text-danger">{errors.variants.root.message}</p>}
        {variants.fields.map((field, index) => {
          const problem = errors.variants?.[index];
          return (
            <div key={field.id} role="group" aria-label={`Option ${index + 1}`} className="space-y-3 rounded-md border p-3">
              <div className="grid grid-cols-2 gap-3">
                <Field label="Size"><Input {...register(`variants.${index}.size`)} /></Field>
                <Field label="Colour"><Input {...register(`variants.${index}.colour`)} /></Field>
                <Field label="SKU"><Input {...register(`variants.${index}.sku`)} /></Field>
                <Field label="In stock" error={problem?.stock?.message}>
                  <Input inputMode="numeric" {...register(`variants.${index}.stock`)} />
                </Field>
                <Field label="Own price" hint="Empty uses the product price" error={problem?.price?.message} className="col-span-2">
                  <Input inputMode="decimal" {...register(`variants.${index}.price`)} />
                </Field>
              </div>
              {variants.fields.length > 1 && (
                <Button variant="ghost" size="sm" onClick={() => variants.remove(index)}><Trash2 /> Remove option {index + 1}</Button>
              )}
            </div>
          );
        })}
        <Button variant="outline" size="sm" onClick={() => variants.append(NEW_VARIANT)}><Plus /> Add option</Button>
      </fieldset>
      <Button type="submit" disabled={save.isPending}>Save product</Button>
    </form>
  );
}
