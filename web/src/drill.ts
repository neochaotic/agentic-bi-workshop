// What a click on a bar, a point or a row can do next. Pure functions: the
// state is only a list of steps, and the server checks every one of them.
import type { Chart, Filters, Step } from "./api";

/** The dimension a chart is split by now; undefined when there is no single one (a KPI, a wide table). */
export function dimensionOf(chart: Chart, drill: Step[]): string | undefined {
  return drill.at(-1)?.by ?? (chart.dimensions?.length === 1 ? chart.dimensions[0] : undefined);
}

/** The members the chart is inside of, from the top. */
export function inside(chart: Chart, drill: Step[]): { dimension: string; member: string }[] {
  return drill.map((s, i) => ({ dimension: dimensionOf(chart, drill.slice(0, i))!, member: s.member }));
}

/** Where a member can go from here: not where we are, nor where we came from, nor a dimension
 * the page filters (it would draw a single bar). */
export function nextDimensions(chart: Chart, drill: Step[], filters: Filters): string[] {
  const used = [dimensionOf(chart, drill), ...inside(chart, drill).map((l) => l.dimension)];
  return (chart.drill ?? []).filter((d) => !used.includes(d) && !filters[d]?.length);
}

/** Keeps the part of a drill that the page filters still allow. */
export function fitDrill(chart: Chart, drill: Step[], filters: Filters): Step[] {
  const bad = inside(chart, drill).findIndex((l) => filters[l.dimension]?.length && !filters[l.dimension].includes(l.member));
  return bad < 0 ? drill : drill.slice(0, bad);
}

/** The questions about the whole chart. */
export const chartQuestions = (chart: Chart) => (chart.ask ?? []).filter((q) => !q.includes("{member}"));

/** The questions about one member. The YAML writes them for the chart's own dimension, so deeper
 * down, or without any, a general one takes their place. */
export function memberQuestions(chart: Chart, drill: Step[], member: string, metric: string): string[] {
  const written = drill.length ? [] : (chart.ask ?? []).filter((q) => q.includes("{member}"));
  if (written.length) return written.map((q) => q.replaceAll("{member}", () => short(member)));
  return [`What explains the ${metric} of ${[...drill.map((s) => s.member), member].map(short).join(", ")}?`];
}

export const short = (s: string) => (s.length > 80 ? `${s.slice(0, 79)}…` : s);

/** "Store region" -> "All store regions", "Category" -> "All categories". */
export function allOf(label: string): string {
  const one = label.toLowerCase();
  return `All ${/[^aeiou]y$/.test(one) ? `${one.slice(0, -1)}ies` : `${one}s`}`;
}

interface Box { left: number; top: number; width: number; height: number }

/** Where a popover goes: under the anchor, or above it when there is no room, always inside
 * the window and, when it fits, inside the card. */
export function place(anchor: Box, size: { width: number; height: number }, card: Box, window: { width: number; height: number }) {
  const gap = 8;
  const clamp = (v: number, min: number, max: number) => Math.max(min, Math.min(v, max));
  const under = anchor.top + anchor.height + gap;
  const above = anchor.top - size.height - gap;
  const lowest = window.height - size.height - gap;
  const left = clamp(anchor.left + anchor.width / 2 - size.width / 2, card.left + gap, card.left + card.width - size.width - gap);
  return {
    left: clamp(left, gap, window.width - size.width - gap),
    top: under <= lowest ? under : above >= gap ? above : clamp(under, gap, lowest),
  };
}
