/**
 * Pure string-based Indian currency & percentage formatting (FE-R03).
 * Never converts authoritative Decimal strings to JavaScript floating-point Numbers.
 */

export function groupIndianDigits(intDigits: string): string {
  const clean = intDigits.replace(/^0+(?=\d)/, "");
  if (clean.length <= 3) return clean;
  const tail = clean.slice(-3);
  let head = clean.slice(0, -3);
  const groups: string[] = [];
  while (head.length > 2) {
    groups.unshift(head.slice(-2));
    head = head.slice(0, -2);
  }
  if (head.length > 0) groups.unshift(head);
  return [...groups, tail].join(",");
}

export function formatInrExact(
  decimalStr: string | null | undefined,
  nullLabel = "Not provided",
): string {
  if (decimalStr === null || decimalStr === undefined || decimalStr.trim() === "") {
    return nullLabel;
  }
  const trimmed = decimalStr.trim();
  const match = /^(-)?(\d+)(?:\.(\d+))?$/.exec(trimmed);
  if (!match) return trimmed;
  const isNeg = match[1] === "-";
  const intPart = match[2];
  const fracRaw = match[3] ?? "";
  const frac = fracRaw.length === 0 ? "00" : fracRaw.length === 1 ? `${fracRaw}0` : fracRaw.slice(0, 2);
  const grouped = groupIndianDigits(intPart);
  return `${isNeg ? "\u2212" : ""}\u20b9${grouped}.${frac}`;
}

export function formatPctExact(
  pctStr: string | null | undefined,
  nullLabel = "N/A",
): string {
  if (pctStr === null || pctStr === undefined || pctStr.trim() === "") {
    return nullLabel;
  }
  return `${pctStr.trim()}%`;
}

/**
 * Bounded numeric conversion STRICTLY for SVG visual bar coordinates (never displayed as text!).
 */
export function toChartCoord(decimalStr: string | null | undefined): number {
  if (!decimalStr) return 0;
  const n = Number(decimalStr);
  if (!Number.isFinite(n) || n < 0) return 0;
  return n;
}

export function sanitizeExportFilename(raw: string): string {
  const cleaned = raw
    .replace(/\.\.+/g, "_")
    .replace(/[^a-zA-Z0-9._-]+/g, "_")
    .replace(/^[._]+|[._]+$/g, "");
  return cleaned.length > 0 ? cleaned.slice(0, 120) : "cfo_business_brief.md";
}

export function reconLabel(status: string): string {
  switch (status) {
    case "reconciled":
      return "Reconciled";
    case "not_independently_reconciled":
      return "Not independently reconciled";
    case "reconciliation_failed":
      return "Reconciliation failed";
    default:
      return "Not evaluated";
  }
}
