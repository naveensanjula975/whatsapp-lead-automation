import { expect, test } from "@playwright/test";

import { customerWrites, newCustomer, signIn } from "./helpers";

test("an ad message becomes a lead, the AI answers, and a person takes over", async ({ page, request }) => {
  const customer = newCustomer();
  await signIn(page);
  await expect(page).toHaveURL(/\/app$/);
  await page.goto("/app/conversations");

  // The conversation appears without reloading, and the answer uses the catalogue price.
  await customerWrites(request, customer, "How much is the linen shirt?", "120000000000001");
  await page.getByRole("link", { name: customer.name }).click({ timeout: 20_000 });
  const messages = page.getByRole("list", { name: "Messages" });
  await expect(messages.getByText(/LKR\s4,990\.00/)).toBeVisible({ timeout: 20_000 });
  await expect(messages.getByText("Read", { exact: true })).toBeVisible({ timeout: 20_000 });

  // A person takes over and replies.
  await page.getByRole("button", { name: "Take over" }).click();
  await page.getByRole("textbox", { name: "Reply" }).fill("Shall I keep one aside for you?");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(messages.getByText("Shall I keep one aside for you?")).toBeVisible();

  // The AI stays silent while a person is in control.
  await customerWrites(request, customer, "Yes please, size M");
  await expect(messages.getByText("Yes please, size M")).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(5_000);
  await expect(messages.getByText(/^AI,/)).toHaveCount(1);

  // The lead keeps where it came from.
  await page.goto("/app/leads");
  await expect(page.getByText(customer.name).first()).toBeVisible();
});

test("a support agent sees only what the role allows", async ({ page }) => {
  await signIn(page, "support@demo.example");
  const menu = page.getByRole("navigation", { name: "Main" });
  await expect(menu.getByRole("link", { name: "Conversations" })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Billing" })).toHaveCount(0);
  await expect(menu.getByRole("link", { name: "Automations" })).toHaveCount(0);
});

test("a platform administrator reaches the admin area and no business data", async ({ page }) => {
  await signIn(page, "admin@demo.example");
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole("heading", { name: "Platform overview" })).toBeVisible();
  await page.goto("/app/conversations");
  await expect(page).toHaveURL(/\/admin$/);
});
