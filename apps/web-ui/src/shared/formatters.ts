const INR_FORMATTER = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

const IST_DATE_TIME_FORMATTER = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: true,
});

/**
 * Format an integer annual salary in Indian Rupees (e.g. 2500000 -> "₹25,00,000").
 */
export function formatInr(amount: number): string {
  return INR_FORMATTER.format(Math.round(amount));
}

/**
 * Format a UTC ISO-8601 timestamp in Asia/Kolkata (IST) for UI display.
 */
export function formatIstDateTime(isoUtc: string): string {
  const parsed = new Date(isoUtc);
  if (Number.isNaN(parsed.getTime())) {
    return isoUtc;
  }
  return `${IST_DATE_TIME_FORMATTER.format(parsed)} IST`;
}
