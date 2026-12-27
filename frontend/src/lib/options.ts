/** Choices offered in forms. */

export const INDUSTRIES = [
  ["retail", "Retail and fashion"],
  ["food", "Food and restaurants"],
  ["education", "Education"],
  ["real_estate", "Property"],
  ["travel", "Travel and hotels"],
  ["beauty", "Beauty and salons"],
  ["automotive", "Vehicles"],
  ["healthcare", "Healthcare"],
  ["services", "Professional services"],
  ["other", "Other"],
] as const;

/** Currencies with two decimal places, because amounts are stored in hundredths. */
export const CURRENCIES = ["LKR", "USD", "EUR", "GBP", "INR", "AUD", "CAD", "SGD", "AED", "MYR", "THB"];

export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function timezones() {
  const zones = new Set(Intl.supportedValuesOf("timeZone"));
  // Browsers may leave these out, and they are the defaults here.
  zones.add("Asia/Colombo");
  zones.add("UTC");
  return [...zones].sort();
}
