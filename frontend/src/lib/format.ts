/** Display helpers. Stored times are UTC and shown in the business's timezone. */

export const UNAVAILABLE = "Unavailable";

/** Amounts are stored in hundredths of a currency unit. */
export function money(minor: number | null | undefined, currency: string) {
  if (minor === null || minor === undefined) return UNAVAILABLE;
  return new Intl.NumberFormat("en-LK", { style: "currency", currency, currencyDisplay: "code" }).format(minor / 100);
}

export function number(value: number | null | undefined) {
  return value === null || value === undefined ? UNAVAILABLE : new Intl.NumberFormat("en").format(value);
}

export function percent(value: number | null | undefined) {
  if (value === null || value === undefined) return UNAVAILABLE;
  return new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 1 }).format(value);
}

export function duration(seconds: number | null | undefined) {
  if (seconds === null || seconds === undefined) return UNAVAILABLE;
  if (seconds < 60) return `${Math.round(seconds)} s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  return `${(seconds / 3600).toFixed(1)} h`;
}

export function bytes(value: number) {
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${Math.round(value / 1024)} KB`;
  return `${(value / 1024 / 1024).toFixed(1)} MB`;
}

export function dateTime(iso: string | null | undefined, timeZone?: string) {
  if (!iso) return "Never";
  return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone }).format(new Date(iso));
}

export function time(iso: string, timeZone?: string) {
  return new Intl.DateTimeFormat("en-GB", { timeStyle: "short", timeZone }).format(new Date(iso));
}

/** Time for today, otherwise the day. */
export function shortTime(iso: string, timeZone?: string, now = new Date()) {
  const day = new Intl.DateTimeFormat("en-GB", { dateStyle: "short", timeZone });
  const date = new Date(iso);
  if (day.format(date) === day.format(now)) return time(iso, timeZone);
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone }).format(date);
}

/** "lead_form" becomes "Lead form". */
export function label(value: string) {
  const text = value.replaceAll("_", " ");
  const known: Record<string, string> = {
    "whatsapp ad": "WhatsApp ad", "whatsapp organic": "WhatsApp, no ad", ai: "AI", pdf: "PDF", csv: "CSV",
    faq: "FAQ", en: "English", si: "Sinhala", ta: "Tamil", mixed: "Mixed languages",
  };
  return known[text] ?? text.charAt(0).toUpperCase() + text.slice(1);
}

/** The calendar date in a timezone, as YYYY-MM-DD. */
export function isoDate(date: Date, timeZone?: string) {
  return new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone }).format(date);
}

/** Turn a typed price such as "2,500.50" into hundredths, or null if it is not a price. */
export function parseMoney(text: string) {
  const clean = text.replaceAll(",", "").trim();
  if (!/^\d+(\.\d{1,2})?$/.test(clean)) return null;
  return Math.round(Number(clean) * 100);
}

export const WINDOW_MS = 24 * 60 * 60 * 1000;

/** WhatsApp allows free-form messages for 24 hours after the customer's last message. */
export function windowRemaining(lastInbound: string | null, now = Date.now()) {
  return lastInbound ? Math.max(0, new Date(lastInbound).getTime() + WINDOW_MS - now) : 0;
}
