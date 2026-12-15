import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";

echarts.use([BarChart, LineChart, GridComponent, LegendComponent, TooltipComponent, SVGRenderer]);

interface Props {
  option: echarts.EChartsCoreOption;
  label: string;
  /** Called with the row that was clicked, where its mark is, and the element that keeps the focus. */
  onPick?: (row: number, anchor: DOMRect, from: HTMLElement) => void;
  /** Height in pixels; bar charts grow with their rows so every label stays readable. */
  height?: number;
}

/** A thin React wrapper around ECharts. */
export function EChart({ option, label, onPick, height }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const picked = useRef(onPick);
  picked.current = onPick; // the chart is drawn once per option; a click calls the latest handler
  useEffect(() => {
    const node = el.current;
    if (!node) return;
    const chart = echarts.init(node, undefined, { renderer: "svg" });
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    chart.setOption({ ...option, animation: !still });
    // The whole band of a bar or a month answers, not only the mark: a thin bar or a
    // small point is hard to hit, above all with a finger.
    const horizontal = (option.yAxis as { type: string }).type === "category";
    const count = ((horizontal ? option.yAxis : option.xAxis) as { data: unknown[] }).data.length;
    const values = (option.series as { data: number[] }[])[0].data;
    const bandAt = (x: number, y: number) => {
      const at = chart.convertFromPixel({ seriesIndex: 0 }, [x, y])?.[horizontal ? 1 : 0];
      return at >= 0 && at < count ? at : -1;
    };
    // The browser's own click, not the one of ECharts: that one fires too early on a touch screen.
    const click = (e: MouseEvent) => {
      const box = node.getBoundingClientRect();
      const x = e.clientX - box.left;
      const y = e.clientY - box.top;
      const i = bandAt(x, y);
      if (i < 0 || !picked.current) return;
      chart.dispatchAction({ type: "hideTip" });
      const [markX, markY] = chart.convertToPixel({ seriesIndex: 0 }, horizontal ? [0, i] : [i, values[i] ?? 0]);
      const size = 20;
      const anchor = new DOMRect(box.left + (horizontal ? x : markX) - size / 2, box.top + markY - size / 2, size, size);
      picked.current(horizontal ? count - 1 - i : i, anchor, node); // bars are drawn from the bottom up
    };
    node.addEventListener("click", click);
    chart.getZr().on("mousemove", (e) => chart.getZr().setCursorStyle(picked.current && bandAt(e.offsetX, e.offsetY) >= 0 ? "pointer" : "default"));
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(node);
    return () => {
      node.removeEventListener("click", click);
      ro.disconnect();
      chart.dispose();
    };
  }, [option]);
  return <div ref={el} className="echart" role="img" tabIndex={-1} aria-label={label} style={height ? { height } : undefined} />;
}
