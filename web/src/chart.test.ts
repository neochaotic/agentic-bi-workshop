import { describe, expect, it } from "vitest";
import { buildOption, tidy } from "./chart";
import type { Chart, Model } from "./api";

const model: Model = {
  questions: [],
  metrics: { net_revenue: { label: "Revenue", format: "currency" } },
  dimensions: { category: { label: "Category", type: "string" }, month: { label: "Month", type: "string" } },
};
const colors = { series: ["#111111", "#222222"], text: "#333333", border: "#444444", font: "Inter" };

describe("buildOption", () => {
  it("draws a bar chart horizontally, biggest on top", () => {
    const chart: Chart = { id: "c", title: "", type: "bar", width: 6, metrics: ["net_revenue"], dimensions: ["category"] };
    const res = { model: "sales", columns: ["category", "net_revenue"], rows: [["A", 30], ["B", 10]], sql: "", source: "sample", bytes_processed: 0 };
    const o = buildOption(chart, model, res, colors);
    expect(o.yAxis).toMatchObject({ type: "category", data: ["B", "A"] });
    expect(o.series[0]).toMatchObject({ type: "bar", name: "Revenue", data: [10, 30] });
    expect(o.color).toEqual(colors.series);
  });

  it("draws a line chart over a category x axis", () => {
    const chart: Chart = { id: "c", title: "", type: "line", width: 6, metrics: ["net_revenue"], dimensions: ["month"] };
    const res = { model: "sales", columns: ["month", "net_revenue"], rows: [["2025-01", 1], ["2025-02", 2]], sql: "", source: "sample", bytes_processed: 0 };
    const o = buildOption(chart, model, res, colors);
    expect(o.xAxis).toMatchObject({ type: "category", data: ["2025-01", "2025-02"] });
    expect(o.series[0]).toMatchObject({ type: "line", data: [1, 2] });
  });
});

it("drops a member-less row only when it has no number", () => {
  const res = (rows: unknown[][]) => ({ model: "m", columns: ["reason", "refunds"], rows, sql: "", source: "", bytes_processed: 0 });
  expect(tidy(res([["Defective", 5], [null, 0]]), 1).rows).toEqual([["Defective", 5]]);
  expect(tidy(res([["Defective", 5], [null, 3]]), 1).rows).toHaveLength(2);
  expect(tidy(res([[null]]), 0).rows).toHaveLength(1);
});

it("adds a legend only when there are two metrics, and names empty categories", () => {
  const two: Model = { ...model, metrics: { ...model.metrics, gross_margin: { label: "Margin", format: "currency" } } };
  const chart: Chart = { id: "c", title: "", type: "bar", width: 6, metrics: ["net_revenue", "gross_margin"], dimensions: ["category"] };
  const res = { model: "sales", columns: ["category", "net_revenue", "gross_margin"], rows: [[null, 3, 1], ["A", 2, 1]], sql: "", source: "sample", bytes_processed: 0 };
  const o = buildOption(chart, two, res, colors);
  expect(o.legend).toBeTruthy();
  expect(o.yAxis).toMatchObject({ data: ["A", "(none)"] });
  const one = buildOption({ ...chart, metrics: ["net_revenue"] }, model, { ...res, columns: ["category", "net_revenue"], rows: [["A", 1]] }, colors);
  expect(one.legend).toBeUndefined();
});
