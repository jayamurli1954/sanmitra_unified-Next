/**
 * Fixed-allowlist pure TypeScript hash router (FE-03).
 * Never stores tokens, financial values, or arbitrary redirect targets in URLs.
 */

import type { RouteId } from "../types";

export const ALLOWED_ROUTES: readonly RouteId[] = [
  "dashboard",
  "diagnostics-accounting",
  "upload",
  "history",
  "receivables",
  "payables",
  "liquidity",
  "treasury",
  "planning",
  "cost-strategy",
  "capex-finance",
  "risk-growth",
  "risks",
  "actions",
  "brief",
  "board-pack",
  "compliance",
  "transform-partnering",
  "settings",
] as const;

export function parseHashRoute(hash: string): { route: RouteId; unknown: boolean } {
  const raw = hash.replace(/^#\/?/, "").trim().toLowerCase();
  if (raw === "") return { route: "dashboard", unknown: false };
  if ((ALLOWED_ROUTES as readonly string[]).includes(raw)) {
    return { route: raw as RouteId, unknown: false };
  }
  return { route: "dashboard", unknown: true };
}

export function buildHashRoute(route: RouteId): string {
  return `#/${route}`;
}
