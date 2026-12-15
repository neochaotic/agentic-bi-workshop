import { expect, it } from "vitest";
import { pageFromHash, pageOf } from "./PageTabs";

const chart = { id: "a", title: "A", type: "kpi" as const, width: 12, metrics: ["orders"], dimensions: null };
const pages = [{ id: "overview", title: "Overview", charts: [chart] }, { id: "stores", title: "Stores", charts: [chart] }];

it("reads the dashboard and its tab from the link", () => {
  expect(pageFromHash("#sales/stores")).toEqual(["sales", "stores"]);
  expect(pageFromHash("#sales")).toEqual(["sales", ""]);
  expect(pageFromHash("")).toEqual(["", ""]);
});

it("opens the tab asked for, else the first, and none without pages", () => {
  expect(pageOf({ pages }, "stores")).toBe("stores");
  expect(pageOf({ pages }, "nope")).toBe("overview");
  expect(pageOf({ pages: null }, "stores")).toBe("");
});
