import { useMemo } from "react";
import type { Answer, Model, QueryResult } from "./api";
import { buildOption, themeColors } from "./chart";
import { EChart } from "./EChart";

const MOST_BARS = 12;

/** The numbers of an answer as one chart, when they read well as one: an official
 * query by a single dimension, with metrics that share an axis. The last such
 * query wins, because the agent narrows down as it goes. */
export function chartOf(answer: Answer, model: Model): { type: "bar" | "line"; res: QueryResult; by: string; cut: boolean } | null {
  for (const q of [...answer.queries].reverse()) {
    if (q.model === "bigquery-data-agent" || q.rows.length < 2) continue;
    // a dimension with one value in every row is a filter: it adds nothing to the chart
    const dims = q.columns.filter((c, i) => c in model.dimensions && q.rows.some((r) => r[i] !== q.rows[0][i]));
    const metrics = q.columns.filter((c) => c in model.metrics);
    if (dims.length !== 1 || !metrics.length) continue;
    const by = dims[0];
    const most = (m: string) => Math.max(...q.rows.map((r) => Math.abs(Number(r[q.columns.indexOf(m)]) || 0)));
    const top = most(metrics[0]);
    // one axis: the same unit and a similar size, or the small one becomes a flat line
    const same = metrics.filter((m) => model.metrics[m].format === model.metrics[metrics[0]].format && most(m) <= top * 5 && most(m) >= top / 5).slice(0, 3);
    const type = model.dimensions[by].time ? "line" : "bar";
    const keep = [by, ...(type === "bar" ? same.slice(0, 1) : same)];
    const at = keep.map((c) => q.columns.indexOf(c));
    const rows = q.rows.filter((r) => r[at[0]] !== null).map((r) => at.map((i) => r[i]));
    if (type === "line") rows.sort((a, b) => String(a[0]).localeCompare(String(b[0]), undefined, { numeric: true }));
    const cut = type === "bar" && rows.length > MOST_BARS;
    return { type, by, cut, res: { ...q, columns: keep, rows: cut ? rows.slice(0, MOST_BARS) : rows } };
  }
  return null;
}

export function AnswerChart({ answer, model }: { answer: Answer; model: Model }) {
  const chart = useMemo(() => chartOf(answer, model), [answer, model]);
  const title = chart ? `${chart.res.columns.slice(1).map((m) => model.metrics[m].label).join(", ")} by ${model.dimensions[chart.by].label.toLowerCase()}` : "";
  const option = useMemo(
    () => chart && buildOption({ id: "answer", title, type: chart.type, width: 12, metrics: chart.res.columns.slice(1), dimensions: [chart.by] }, model, chart.res, themeColors(), true),
    [chart, title, model],
  );
  if (!chart || !option) return null;
  return (
    <figure className="answer-chart">
      <figcaption>{title}</figcaption>
      <EChart option={option} label={`${title}, as a ${chart.type} chart. The rows are under See the SQL.`} />
      {chart.cut && <p className="muted small">Showing the first {MOST_BARS} only.</p>}
    </figure>
  );
}
