import type { RiskCategory, RiskTier } from "./api";

export const CATEGORIES: RiskCategory[] = ["compliance", "financial", "operational"];
export const TIERS: RiskTier[] = ["Low", "Medium", "High", "Critical"];

export const CATEGORY_LABEL: Record<RiskCategory, string> = {
  compliance: "Compliance",
  financial: "Financial",
  operational: "Operational",
};

export const CATEGORY_COLOR: Record<RiskCategory, string> = {
  compliance: "var(--cat-compliance)",
  financial: "var(--cat-financial)",
  operational: "var(--cat-operational)",
};

export const TIER_COLOR: Record<RiskTier, string> = {
  Low: "var(--tier-low)",
  Medium: "var(--tier-medium)",
  High: "var(--tier-high)",
  Critical: "var(--tier-critical)",
};

export function formatDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function formatPercent(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

export function formatScore(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

const ACRONYMS = new Set(["usd", "eur", "gbp", "pii", "soc2", "soc", "iso", "iso27001", "gdpr", "sla", "api", "id",
  "eu", "us", "uk", "apac", "emea", "dpa", "pct", "kpi", "it", "hr", "ceo", "cfo", "cto", "url"]);

export function humanizeKey(key: string): string {
  const words = key.replace(/[_-]+/g, " ").trim().split(/\s+/).filter(Boolean);
  return words
    .map((w, i) => {
      const lower = w.toLowerCase();
      if (lower === "pct") return "%";
      if (ACRONYMS.has(lower)) return lower === "iso27001" ? "ISO 27001" : w.toUpperCase();
      return i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w;
    })
    .join(" ");
}

export function formatProfileValue(value: unknown): string {
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") return value.toLocaleString();
  return String(value);
}
