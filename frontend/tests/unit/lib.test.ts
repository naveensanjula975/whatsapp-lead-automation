import { Timestamp } from "firebase/firestore";
import { afterEach, describe, expect, it, vi } from "vitest";

import { toRequest } from "@/components/catalog/product-form";
import { choicesContent } from "@/components/inbox/choices-dialog";
import { fillTemplate } from "@/components/inbox/template-dialog";
import { api, ApiError, buildQuery } from "@/lib/api";
import { safeNext } from "@/lib/auth";
import { toApiShape } from "@/lib/data";
import { isoDate, label, money, parseMoney, percent, shortTime, UNAVAILABLE, windowRemaining } from "@/lib/format";

vi.mock("@/lib/firebase", () => ({
  firebase: () => ({ auth: { currentUser: { getIdToken: () => Promise.resolve("id-token") } }, db: {} }),
}));

describe("format", () => {
  it("shows stored hundredths as an amount", () => {
    expect(money(499000, "LKR")).toMatch(/^LKR\s4,990\.00$/);
    expect(money(0, "LKR")).toMatch(/0\.00$/);
  });

  it("says when a figure is unavailable instead of showing zero", () => {
    expect(money(null, "LKR")).toBe(UNAVAILABLE);
    expect(percent(null)).toBe(UNAVAILABLE);
    expect(percent(0)).toBe("0%");
  });

  it.each([["2,500.50", 250050], ["19.99", 1999], ["0", 0], ["-5", null], ["1.999", null], ["free", null], ["", null]])(
    "reads the price %j as %j", (text, expected) => expect(parseMoney(text)).toBe(expected),
  );

  it("uses the business's calendar day", () => {
    const evening = new Date("2026-03-02T19:00:00Z");
    expect(isoDate(evening, "Asia/Colombo")).toBe("2026-03-03");
    expect(isoDate(evening, "UTC")).toBe("2026-03-02");
    expect(shortTime("2026-03-02T19:00:00Z", "Asia/Colombo", evening)).toBe("00:30");
  });

  it("counts down the 24-hour window", () => {
    const now = Date.parse("2026-03-02T12:00:00Z");
    expect(windowRemaining("2026-03-02T11:00:00Z", now)).toBe(23 * 3_600_000);
    expect(windowRemaining("2026-03-01T11:00:00Z", now)).toBe(0);
    expect(windowRemaining(null, now)).toBe(0);
  });

  it("turns stored names into words", () => {
    expect(label("lead_form")).toBe("Lead form");
    expect(label("ai")).toBe("AI");
  });
});

describe("safeNext", () => {
  it.each([
    "https://evil.example", "//evil.example", "/\\evil.example", "/\t/evil.example", "/\n/evil.example",
    "/.//evil.example", "/a/..//evil.example", "//", "javascript:alert(1)", "", null,
  ])(
    "refuses %j", (value) => expect(safeNext(value)).toBe("/app"),
  );

  it("keeps a path on this site", () => expect(safeNext("/app/leads?id=1")).toBe("/app/leads?id=1"));
});

describe("api", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("leaves empty values out of the query", () => {
    expect(buildQuery({ search: "a b", status: "", cursor: null, page: 0, open: false })).toBe("?search=a+b&page=0&open=false");
    expect(buildQuery()).toBe("");
  });

  it("sends the user's token and a JSON body", async () => {
    const fetch = vi.fn(async () => Response.json({ id: "1" }));
    vi.stubGlobal("fetch", fetch);
    await expect(api("/leads", { method: "POST", body: { name: "Amaya" } })).resolves.toEqual({ id: "1" });
    expect(fetch).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/leads",
      expect.objectContaining({
        method: "POST", body: '{"name":"Amaya"}',
        headers: { Authorization: "Bearer id-token", "Content-Type": "application/json" },
      }),
    );
  });

  it("turns the server's error shape into an ApiError", async () => {
    const body = { error: { code: "policy_blocked", message: "The window is closed", request_id: "r1" } };
    vi.stubGlobal("fetch", vi.fn(async () => Response.json(body, { status: 409 })));
    const error = await api("/x").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 409, code: "policy_blocked", message: "The window is closed", requestId: "r1" });
  });

  it("explains a lost connection", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    await expect(api("/x")).rejects.toMatchObject({ code: "network_error" });
  });
});

describe("message content", () => {
  it("uses buttons for up to three choices and a list for more", () => {
    expect(choicesContent("Size?", ["S", "M", "L"])).toMatchObject({ kind: "buttons", buttons: [{ id: "choice_1", title: "S" }, {}, {}] });
    expect(choicesContent("Size?", ["S", "M", "L", "XL"])).toMatchObject({ kind: "list", button: "See choices" });
  });

  it("fills template variables and leaves missing ones visible", () => {
    expect(fillTemplate("Hi {{1}}, order {{2}}", ["Amaya", ""])).toBe("Hi Amaya, order {{2}}");
  });
});

describe("live rows", () => {
  it("converts Firestore timestamps at any depth", () => {
    const at = Timestamp.fromDate(new Date("2026-03-02T06:00:00Z"));
    expect(toApiShape({ at, list: [{ at }], none: null })).toEqual({
      at: "2026-03-02T06:00:00.000Z", list: [{ at: "2026-03-02T06:00:00.000Z" }], none: null,
    });
  });
});

describe("product request", () => {
  it("sends hundredths, nulls for empty fields, and existing option ids", () => {
    const request = toRequest({
      name: "Shirt", description: "", category: "", price: "4,990", discount: "10", images: "https://a.example/1.jpg\n\n",
      variants: [
        { variantId: "v1", size: "M", colour: "", sku: "", price: "", stock: "5" },
        { variantId: "", size: "L", colour: "", sku: "", price: "5200.50", stock: "0" },
      ],
    });
    expect(request).toMatchObject({ price_minor: 499000, discount_percent: 10, image_urls: ["https://a.example/1.jpg"] });
    expect(request.variants[0]).toEqual({ id: "v1", size: "M", colour: null, sku: null, price_minor: null, stock: 5 });
    expect(request.variants[1]).toEqual({ size: "L", colour: null, sku: null, price_minor: 520050, stock: 0 });
  });
});
