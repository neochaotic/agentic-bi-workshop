import type { Metric } from "./api";

const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const currency = new Intl.NumberFormat("en-US", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });

/** Formats a metric value for people. */
export function formatValue(value: unknown, format: Metric["format"] | undefined): string {
  const n = typeof value === "number" ? value : Number(value);
  if (value === null || value === undefined || Number.isNaN(n)) return "—";
  if (format === "currency") return currency.format(n);
  if (format === "percent") return percent.format(n);
  return number.format(n);
}

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

/** Short form for chart axes: $1.2M, 35K, 8%. */
export function formatAxis(value: number, format: Metric["format"] | undefined): string {
  if (format === "percent") return percent.format(value);
  return (format === "currency" ? "R$" : "") + compact.format(value);
}
