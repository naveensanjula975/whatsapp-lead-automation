import { createHmac, randomUUID } from "node:crypto";

import { expect, type APIRequestContext, type Page } from "@playwright/test";

const API = process.env.E2E_API_URL ?? "http://localhost:8000";
const APP_SECRET = process.env.META_APP_SECRET ?? "dev-app-secret";

export async function signIn(page: Page, email = "owner@demo.example") {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("demo-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

export interface SimulatedCustomer {
  name: string;
  phone: string;
}

export function newCustomer(): SimulatedCustomer {
  const digits = String(Date.now()).slice(-7);
  return { name: `Visitor ${digits}`, phone: `9470${digits}` };
}

/** Delivers a signed webhook in Meta's format. The `sim.` prefix labels the record as synthetic. */
export async function customerWrites(request: APIRequestContext, customer: SimulatedCustomer, text: string, adId?: string) {
  const message = {
    from: customer.phone, id: `sim.${randomUUID()}`, timestamp: String(Math.floor(Date.now() / 1000)), type: "text", text: { body: text },
    ...(adId && {
      referral: {
        source_url: `https://fb.me/simulated-${adId}`, source_id: adId, source_type: "ad", headline: "New season collection",
        body: "Message us on WhatsApp to order", media_type: "image", ctwa_clid: `simulated-click-${adId}`,
      },
    }),
  };
  const body = JSON.stringify({
    object: "whatsapp_business_account",
    entry: [{
      id: "200000000000001", time: 0,
      changes: [{
        field: "messages",
        value: {
          messaging_product: "whatsapp", metadata: { display_phone_number: "94110000000", phone_number_id: "100000000000001" },
          contacts: [{ wa_id: customer.phone, profile: { name: customer.name } }], messages: [message],
        },
      }],
    }],
  });
  const response = await request.post(`${API}/api/v1/webhooks/whatsapp`, {
    headers: {
      "Content-Type": "application/json",
      "X-Hub-Signature-256": `sha256=${createHmac("sha256", APP_SECRET).update(body).digest("hex")}`,
    },
    // A buffer is sent as it is, so the signature still matches.
    data: Buffer.from(body),
  });
  expect(response.status()).toBe(200);
}
