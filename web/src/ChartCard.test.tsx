import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, type Chart, type Filters, type Model, type QueryResult, type Step } from "./api";
import { ChartCard } from "./ChartCard";

// The drawing needs a real browser; here a "chart" is a button that clicks its first bar.
vi.mock("./EChart", () => ({
  EChart: ({ onPick, label }: { onPick?: (row: number, anchor: DOMRect, from: HTMLElement) => void; label: string }) => (
    <button aria-label={label} onClick={(e) => onPick?.(0, e.currentTarget.getBoundingClientRect(), e.currentTarget)}>first bar</button>
  ),
}));

const model: Model = {
  questions: [],
  metrics: { gross_margin_pct: { label: "Gross margin %", format: "percent" } },
  dimensions: { category: { label: "Category", type: "string" }, store: { label: "Store", type: "string" }, month: { label: "Month", type: "string" }, channel: { label: "Channel", type: "string" } },
};
const chart: Chart = {
  id: "margin", title: "Margin by category", type: "bar", width: 6, metrics: ["gross_margin_pct"], dimensions: ["category"],
  drill: ["store", "month"], ask: ["Did the sale pay off?", "What weighs on {member}?"],
};
const rows = (by: string, type: Chart["type"], data: unknown[][], more = {}): QueryResult =>
  ({ model: "sales", columns: [by, "gross_margin_pct"], rows: data, sql: "SELECT 1", source: "sample", bytes_processed: 0, type, ignored: [], cut: false, ...more });
const byCategory = rows("category", "bar", [["Home", 0.214], ["Toys", 0.3]]);
const byStore = rows("store", "bar", [["Recife", 0.1]]);

const ask = vi.fn();
const open = vi.fn();
const onFilter = vi.fn();
let query: ReturnType<typeof vi.spyOn>;

function Card({ chart: c = chart, start = {}, chat = true }: { chart?: Chart; start?: Filters; chat?: boolean }) {
  const [drill, setDrill] = useState<Step[]>([]);
  const [filters, setFilters] = useState<Filters>(start);
  return (
    <>
      <button onClick={() => setFilters({ year: ["2025"] })}>2025</button>
      <ChartCard dashboard="sales" chart={c} model={model} filters={filters} drill={drill} onDrill={setDrill} onFilter={onFilter}
        chat={chat ? { busy: false, open, ask } : undefined} />
    </>
  );
}

beforeEach(() => {
  query = vi.spyOn(api, "chart").mockImplementation(async (_d, _c, _f, drill) => (drill.length ? byStore : byCategory));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

const openTable = async () => {
  fireEvent.click(await screen.findByText("Show table"));
  return screen.findByRole("button", { name: "Home" });
};

it("opens a menu for the bar, splits it, and goes back by the path", async () => {
  render(<Card />);
  fireEvent.click(await screen.findByText("first bar"));
  expect(screen.getByRole("dialog", { name: "Category Home, 21.4%" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "See Home by store" }));

  await waitFor(() => expect(query).toHaveBeenLastCalledWith("sales", "margin", {}, [{ member: "Home", by: "store" }]));
  const path = within(screen.getByRole("navigation", { name: "Drill-down path" }));
  expect(document.activeElement?.textContent).toBe("Home by store");
  expect(screen.queryByRole("dialog")).toBeNull();

  fireEvent.click(await screen.findByRole("button", { name: /Margin by category, Home, by store/ }));
  expect(screen.getByRole("dialog", { name: "Store Recife, 10.0%" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /by store$/ })).toBeNull(); // where we are
  expect(screen.getByRole("button", { name: "See Recife by month" })).toBeTruthy();
  expect(screen.getByText("What explains the Gross margin % of Home, Recife?")).toBeTruthy();

  fireEvent.click(path.getByRole("button", { name: "All categories" }));
  await waitFor(() => expect(query).toHaveBeenLastCalledWith("sales", "margin", {}, []));
  expect(screen.queryByRole("navigation")).toBeNull();
});

it("sends a ready question about the member, and one about the chart", async () => {
  render(<Card />);
  fireEvent.click(await screen.findByText("first bar"));
  fireEvent.click(screen.getByText("What weighs on Home?"));
  expect(ask).toHaveBeenLastCalledWith(chart, "What weighs on Home?", "Home");
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(screen.getByText("Did the sale pay off?"));
  expect(ask).toHaveBeenLastCalledWith(chart, "Did the sale pay off?");
});

it("opens the chat about the member for a question the person types", async () => {
  render(<Card />);
  fireEvent.click(await screen.findByText("first bar"));
  fireEvent.click(screen.getByRole("button", { name: "Ask something else about Home…" }));
  expect(open).toHaveBeenLastCalledWith(chart, "Home");
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("works from the keyboard through the table: open, move, Esc, focus back", async () => {
  render(<Card />);
  const home = await openTable();
  home.focus();
  fireEvent.click(home); // what Enter does on a button
  const menu = screen.getByRole("dialog");
  expect(document.activeElement?.textContent).toBe("Store");
  fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
  expect(document.activeElement?.textContent).toBe("Month");
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  expect(menu.isConnected).toBe(false);
  expect(document.activeElement).toBe(home);
});

it("closes when something else is pressed", async () => {
  render(<Card />);
  fireEvent.click(await openTable());
  fireEvent.pointerDown(document.body);
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("filters the page by the member, or takes that filter away", async () => {
  render(<Card />);
  fireEvent.click(await openTable());
  fireEvent.click(screen.getByRole("button", { name: "Filter the page by Home" }));
  expect(onFilter).toHaveBeenLastCalledWith("category", "Home");
  cleanup();
  render(<Card start={{ category: ["Home"] }} />);
  fireEvent.click(await openTable());
  fireEvent.click(screen.getByRole("button", { name: "Remove this page filter" }));
  expect(onFilter).toHaveBeenLastCalledWith("category", null);
});

it("keeps the newest answer when an older one arrives late, and takes no clicks meanwhile", async () => {
  render(<Card />);
  await screen.findByText("first bar");
  const answers: ((r: QueryResult) => void)[] = [];
  query.mockImplementation(() => new Promise<QueryResult>((ok) => answers.push(ok)));
  fireEvent.click(screen.getByText("first bar"));
  fireEvent.click(screen.getByRole("button", { name: "See Home by store" }));
  fireEvent.click(screen.getByText("first bar"));
  expect(screen.queryByRole("dialog")).toBeNull(); // the bars on screen are still the old ones
  fireEvent.click(screen.getByText("2025"));
  answers[1](rows("store", "table", [["newest", 1]]));
  await screen.findByText("newest");
  answers[0](rows("store", "table", [["late", 1]]));
  await Promise.resolve();
  expect(screen.queryByText("late")).toBeNull();
});

it("says what it ignored, what it cut and when there is nothing", async () => {
  query.mockResolvedValue(rows("category", "bar", [["Home", 1]], { ignored: ["channel"], cut: true }));
  render(<Card />);
  expect(await screen.findByText(/Not filtered by Channel/)).toBeTruthy();
  expect(screen.getByText("Showing the first 1 only.")).toBeTruthy();
  cleanup();
  query.mockResolvedValue(rows("category", "bar", []));
  render(<Card />);
  expect(await screen.findByText("No data here with these filters.")).toBeTruthy();
});

it("still works for a dashboard written before drill-down, without the agent", async () => {
  query.mockResolvedValue({ ...byCategory, rows: [[null, 0.2], ["Home", 0.2]] });
  render(<Card chart={{ ...chart, drill: undefined, ask: undefined }} chat={false} />);
  const home = await openTable();
  expect(screen.queryByRole("button", { name: "null" })).toBeNull(); // an empty value is not a member
  fireEvent.click(home);
  const menu = within(screen.getByRole("dialog"));
  expect(menu.getAllByRole("button").map((b) => b.textContent)).toEqual(["Filter the page by Home"]);
});
