// Turns a chart definition and its rows into an ECharts option. A pure
// function: easy to test, and the only place that knows ECharts.
import type { Chart, Model, QueryResult } from "./api";
import { formatAxis, formatValue } from "./format";

/** Reads the colors from theme.css, so charts follow the CSS variables. */
export function themeColors(el: Element = document.documentElement) {
  const css = getComputedStyle(el);
  const v = (name: string) => css.getPropertyValue(name).trim();
  return {
    series: [1, 2, 3, 4, 5, 6].map((i) => v(`--series-${i}`)).filter(Boolean),
    text: v("--text-muted") || "#55665f",
    border: v("--border") || "#dde4df",
    font: v("--font-body") || "sans-serif",
  };
}

export type Colors = ReturnType<typeof themeColors>;

/** Drops the rows that miss a member and without a number: a sale that was not returned
 * has no return reason and no refund, so it says nothing in "refunds by reason". */
export function tidy(res: QueryResult, dimensions: number): QueryResult {
  if (!dimensions) return res;
  const rows = res.rows.filter((r) => r.slice(0, dimensions).every((v) => v !== null) || r.slice(dimensions).some((v) => !!v));
  return rows.length === res.rows.length ? res : { ...res, rows };
}

/** `small` is the chart inside a chat answer: the value goes at the end of each bar,
 * because an axis does not fit. */
export function buildOption(chart: Chart, model: Model, res: QueryResult, colors: Colors, small = false) {
  const metrics = res.columns.slice(1);
  const categories = res.rows.map((r) => String(r[0] ?? "(none)"));
  const horizontal = chart.type === "bar";
  const valueAxis = {
    type: "value" as const,
    splitNumber: horizontal ? 3 : 5,
    axisLabel: {
      show: !(small && horizontal),
      color: colors.text,
      formatter: (v: number) => formatAxis(v, model.metrics[metrics[0]]?.format),
    },
    splitLine: { show: !(small && horizontal), lineStyle: { color: colors.border } },
  };
  const categoryAxis = {
    type: "category" as const,
    data: horizontal ? [...categories].reverse() : categories,
    // bars: every category gets its label; lines (time): skip labels that would overlap
    axisLabel: horizontal ? { color: colors.text, interval: 0, width: small ? 128 : 160, fontSize: small ? 11 : 12, overflow: "truncate" as const } : { color: colors.text, hideOverlap: true },
    axisLine: { lineStyle: { color: colors.border } },
    axisTick: { show: false },
  };
  return {
    color: colors.series,
    textStyle: { fontFamily: colors.font },
    legend: metrics.length > 1 ? { top: 0, left: 0, itemHeight: 8, textStyle: { color: colors.text } } : undefined,
    grid: { left: small ? 0 : 8, right: small && horizontal ? 52 : 16, top: metrics.length > 1 ? 36 : 16, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis" as const,
      valueFormatter: (v: number) => formatValue(v, model.metrics[metrics[0]]?.format),
    },
    xAxis: horizontal ? valueAxis : categoryAxis,
    yAxis: horizontal ? categoryAxis : valueAxis,
    series: metrics.map((m, i) => {
      const data = res.rows.map((r) => r[i + 1] as number);
      return {
        name: model.metrics[m]?.label ?? m,
        type: horizontal ? ("bar" as const) : ("line" as const),
        data: horizontal ? [...data].reverse() : data,
        smooth: false,
        label: small && horizontal ? { show: true, position: "right" as const, fontSize: 11, color: colors.text, formatter: (p: { value: number }) => formatAxis(p.value, model.metrics[m]?.format) } : undefined,
        barMaxWidth: 40, // one bar alone must not fill the card
        symbolSize: 6,
        lineStyle: { width: 3 },
        itemStyle: horizontal ? { borderRadius: [0, 4, 4, 0] } : undefined,
      };
    }),
  };
}
