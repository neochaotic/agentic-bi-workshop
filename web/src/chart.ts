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

export function buildOption(chart: Chart, model: Model, res: QueryResult, colors: Colors) {
  const metrics = res.columns.slice(1);
  const categories = res.rows.map((r) => (r[0] === null || r[0] === undefined ? "(none)" : String(r[0])));
  const horizontal = chart.type === "bar";
  const valueAxis = {
    type: "value" as const,
    splitNumber: horizontal ? 3 : 5,
    axisLabel: {
      color: colors.text,
      formatter: (v: number) => formatAxis(v, model.metrics[metrics[0]]?.format),
    },
    splitLine: { lineStyle: { color: colors.border } },
  };
  const categoryAxis = {
    type: "category" as const,
    data: horizontal ? [...categories].reverse() : categories,
    // bars: every category gets its label; lines (time): skip labels that would overlap
    axisLabel: horizontal ? { color: colors.text, interval: 0 } : { color: colors.text, hideOverlap: true },
    axisLine: { lineStyle: { color: colors.border } },
    axisTick: { show: false },
  };
  return {
    color: colors.series,
    textStyle: { fontFamily: colors.font },
    grid: { left: 8, right: 16, top: metrics.length > 1 ? 36 : 16, bottom: 8, containLabel: true },
    // two or more metrics: a key that says which colour is which
    legend: metrics.length > 1 ? { top: 0, textStyle: { color: colors.text } } : undefined,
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
        symbolSize: 6,
        lineStyle: { width: 3 },
        itemStyle: horizontal ? { borderRadius: [0, 4, 4, 0] } : undefined,
      };
    }),
  };
}
