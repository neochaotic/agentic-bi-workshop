import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api, type Term } from "./api";
import { Terms } from "./Terms";

const term = (name: string): Term => ({
  id: "x", name, source: "Knowledge Catalog", definition: `${name} means this.`, owner: "Finance",
  rules: [{ metric: "sales.x", label: name, formula: "SUM(x)", unit: "currency" }], columns: ["fct_sales.x"], url: "https://c", warning: "",
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("opens a definition from the catalog and closes it", async () => {
  vi.spyOn(api, "term").mockResolvedValue(term("Net revenue"));
  render(<Terms terms={[{ id: "net_revenue", label: "Net revenue", term: true }]} />);
  fireEvent.click(screen.getByRole("button", { name: "Net revenue" }));
  expect(await screen.findByText("Net revenue means this.")).toBeTruthy();
  expect(screen.getByText("SUM(x)")).toBeTruthy();
  expect(screen.getByRole("link").getAttribute("href")).toBe("https://c");
  fireEvent.click(screen.getByRole("button", { name: "Net revenue" }));
  expect(screen.queryByText("Net revenue means this.")).toBeNull();
});

it("ignores a slow answer for a term that is no longer open", async () => {
  let slow: (t: Term) => void = () => {};
  vi.spyOn(api, "term").mockImplementation((id) => (id === "a" ? new Promise((r) => { slow = r; }) : Promise.resolve(term("B"))));
  render(<Terms terms={[{ id: "a", label: "A", term: true }, { id: "b", label: "B", term: true }]} />);
  fireEvent.click(screen.getByRole("button", { name: "A" }));
  fireEvent.click(screen.getByRole("button", { name: "B" }));
  await screen.findByText("B means this.");
  slow(term("A"));
  await Promise.resolve();
  expect(screen.getByText("B means this.")).toBeTruthy();
});

it("does not offer a definition when there is none", () => {
  render(<Terms terms={[{ id: "month", label: "Month", term: false }]} />);
  expect(screen.getByText("Month")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});

it("says when the term cannot be found", async () => {
  vi.spyOn(api, "term").mockRejectedValue(new Error("404"));
  render(<Terms terms={[{ id: "month", label: "Month", term: true }]} />);
  fireEvent.click(screen.getByRole("button", { name: "Month" }));
  expect(await screen.findByText(/no term for this one/)).toBeTruthy();
});
