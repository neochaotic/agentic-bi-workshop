import { expect, it } from "vitest";
import { chartOf } from "./AnswerChart";
import type { Answer, Model } from "./api";

const model = {
  metrics: { rev: { label: "Revenue", format: "currency" }, cost: { label: "Cost", format: "currency" }, rate: { label: "Rate", format: "percent" } },
  dimensions: { year: { label: "Year", time: true }, month: { label: "Month", time: true }, store: { label: "Store" }, cat: { label: "Category" } },
  questions: [],
} as unknown as Model;
const answer = (...queries: { columns: string[]; rows: unknown[][]; model?: string }[]) =>
  ({ text: "", model: "m", queries: queries.map((q) => ({ model: "sales", sql: "", source: "", bytes_processed: 0, ...q })) }) as Answer;

it("draws months as a line, in order, with the metrics that share an axis", () => {
  const c = chartOf(answer({ columns: ["month", "rev", "rate", "cost"], rows: [["2026-02", 2, 0.1, 1], ["2026-01", 1, 0.2, 1]] }), model)!;
  expect(c.type).toBe("line");
  expect(c.res.columns).toEqual(["month", "rev", "cost"]);
  expect(c.res.rows[0]).toEqual(["2026-01", 1, 1]);
});

it("leaves out a metric of another size, which would flatten the line", () => {
  const c = chartOf(answer({ columns: ["month", "rev", "cost"], rows: [["2026-01", 40, 5000], ["2026-02", 30, 5100]] }), model)!;
  expect(c.res.columns).toEqual(["month", "rev"]);
});

it("drops a dimension that is only a filter", () => {
  const c = chartOf(answer({ columns: ["year", "cat", "rev"], rows: [["2026", "Home", 1], ["2026", "Toys", 2]] }), model)!;
  expect([c.type, c.by]).toEqual(["bar", "cat"]);
});

it("uses the last query that reads well as a chart", () => {
  const good = { columns: ["store", "rev"], rows: [["A", 1], ["B", 2]] };
  expect(chartOf(answer(good, { columns: ["rev"], rows: [[3]] }), model)!.by).toBe("store");
});

it("draws nothing for one number, two dimensions or the data agent's own SQL", () => {
  expect(chartOf(answer({ columns: ["rev"], rows: [[3]] }), model)).toBeNull();
  expect(chartOf(answer({ columns: ["store", "cat", "rev"], rows: [["A", "x", 1], ["B", "y", 2]] }), model)).toBeNull();
  expect(chartOf(answer({ columns: ["store", "rev"], rows: [["A", 1], ["B", 2]], model: "bigquery-data-agent" }), model)).toBeNull();
});

it("keeps the first twelve bars and says so", () => {
  const rows = Array.from({ length: 20 }, (_, i) => [`S${i}`, i]);
  const c = chartOf(answer({ columns: ["store", "rev"], rows }), model)!;
  expect([c.res.rows.length, c.cut]).toEqual([12, true]);
});
