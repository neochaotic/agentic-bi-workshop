import type { Metric } from "./api";

const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const small = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }); // NPS 12.35, 1.94 units per order
const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });
const cents = new Intl.NumberFormat("en-US", { style: "currency", currency: "BRL", minimumFractionDigits: 2 });
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });

/** Formats a metric value for people. */
export function formatValue(value: unknown, format: Metric["format"] | undefined): string {
  const n = typeof value === "number" ? value : Number(value);
  if (value === null || value === undefined || Number.isNaN(n)) return "—";
  if (format === "currency") return (Math.abs(n) < 1000 ? cents : currency).format(n);
  if (format === "percent") return percent.format(n);
  return (Math.abs(n) < 1000 ? small : number).format(n);
}

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

/** KPI tiles: full value up to a million, short form above, so big totals fit. */
export function formatKpi(value: unknown, format: Metric["format"] | undefined): string {
  const n = typeof value === "number" ? value : Number(value);
  if (format !== "percent" && Math.abs(n) >= 1e6) return (format === "currency" ? "R$" : "") + compact.format(n);
  return formatValue(value, format);
}

/** Short form for chart axes: $1.2M, 35K, 8%. */
export function formatAxis(value: number, format: Metric["format"] | undefined): string {
  if (format === "percent") return percent.format(value);
  return (format === "currency" ? "R$" : "") + compact.format(value);
}
