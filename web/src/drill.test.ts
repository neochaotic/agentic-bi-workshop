import { describe, expect, it } from "vitest";
import type { Chart, Step } from "./api";
import { allOf, chartQuestions, dimensionOf, fitDrill, inside, memberQuestions, nextDimensions, place } from "./drill";

const chart: Chart = {
  id: "margin", title: "Margin", type: "bar", width: 6, metrics: ["gross_margin_pct"], dimensions: ["category"],
  drill: ["channel", "store", "month"], ask: ["Did the sale pay off?", "Why is {member} low? Is {member} new?"],
};
const homeByStore: Step[] = [{ member: "Home", by: "store" }];
const recifeByMonth: Step[] = [...homeByStore, { member: "Recife", by: "month" }];

describe("drill path", () => {
  it("knows the current dimension and the members above it", () => {
    expect(dimensionOf(chart, [])).toBe("category");
    expect(dimensionOf(chart, recifeByMonth)).toBe("month");
    expect(inside(chart, recifeByMonth)).toEqual([{ dimension: "category", member: "Home" }, { dimension: "store", member: "Recife" }]);
  });

  it("has no members to click without exactly one dimension", () => {
    expect(dimensionOf({ ...chart, dimensions: [] }, [])).toBeUndefined();
    expect(dimensionOf({ ...chart, dimensions: ["a", "b"] }, [])).toBeUndefined();
  });

  it("offers the dimensions that are left", () => {
    expect(nextDimensions(chart, [], {})).toEqual(["channel", "store", "month"]);
    expect(nextDimensions(chart, homeByStore, {})).toEqual(["channel", "month"]);
    expect(nextDimensions(chart, recifeByMonth, {})).toEqual(["channel"]);
    expect(nextDimensions(chart, [], { channel: ["App"], store: [] })).toEqual(["store", "month"]);
    expect(nextDimensions({ ...chart, drill: undefined }, [], {})).toEqual([]); // an old dashboard
  });

  it("keeps the path when the page filters allow it, and cuts it where they do not", () => {
    expect(fitDrill(chart, recifeByMonth, { year: ["2025"], category: ["Home"], channel: [] })).toEqual(recifeByMonth);
    expect(fitDrill(chart, recifeByMonth, { store: ["Curitiba"] })).toEqual(homeByStore);
    expect(fitDrill(chart, recifeByMonth, { category: ["Toys"] })).toEqual([]);
  });
});

describe("ready questions", () => {
  it("splits the questions about the chart from the ones about a member", () => {
    expect(chartQuestions(chart)).toEqual(["Did the sale pay off?"]);
    expect(memberQuestions(chart, [], "Home", "Margin")).toEqual(["Why is Home low? Is Home new?"]);
  });

  it("asks about the whole path when drilled, and has a question for old dashboards", () => {
    expect(memberQuestions(chart, homeByStore, "Recife", "Margin")).toEqual(["What explains the Margin of Home, Recife?"]);
    expect(memberQuestions({ ...chart, ask: undefined }, [], "Home", "Margin")).toEqual(["What explains the Margin of Home?"]);
  });

  it("does not read a member as a replacement pattern, and cuts a long one", () => {
    expect(memberQuestions(chart, [], "$& x", "Margin")[0]).toContain("Why is $& x low?");
    expect(memberQuestions({ ...chart, ask: ["{member}"] }, [], "x".repeat(200), "Margin")[0]).toHaveLength(80);
  });
});

it("names the top of the path", () => {
  expect([allOf("Category"), allOf("Store region"), allOf("Day")]).toEqual(["All categories", "All store regions", "All days"]);
});

describe("popover position", () => {
  const size = { width: 300, height: 200 };
  const card = { left: 20, top: 100, width: 500, height: 320 };
  const view = { width: 1000, height: 600 };
  const at = (left: number, top: number) => ({ left, top, width: 20, height: 20 });

  it("goes under the anchor, centered, inside the card", () => {
    expect(place(at(260, 150), size, card, view)).toEqual({ left: 120, top: 178 });
    expect(place(at(30, 150), size, card, view).left).toBe(28);
    expect(place(at(500, 150), size, card, view).left).toBe(212);
  });

  it("goes above when there is no room below, and stays in the window", () => {
    expect(place(at(260, 500), size, card, view).top).toBe(292);
    expect(place(at(260, 100), size, card, { width: 1000, height: 260 }).top).toBe(52);
    expect(place(at(10, 150), size, { ...card, left: 0, width: 200 }, { width: 320, height: 600 }).left).toBe(8);
  });
});
