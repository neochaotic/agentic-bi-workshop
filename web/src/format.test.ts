import { expect, it } from "vitest";
import { formatAxis, formatValue, formatKpi } from "./format";

it("formats metric values", () => {
  expect(formatValue(1234.5, "currency")).toBe("R$1,235");
  expect(formatValue(0.0834, "percent")).toBe("8.3%");
  expect(formatValue(0.42, "percent")).toBe("42.0%");
  expect(formatValue(1500, "number")).toBe("1,500");
  expect(formatValue(28.3, "number")).toBe("28.3");
  expect(formatValue(2.64, "number")).toBe("2.64");
  expect(formatValue(null, "number")).toBe("—");
  expect(formatValue(7.84, "number")).toBe("7.84"); // average score, not "8"
  expect(formatValue(12, "number")).toBe("12");
  expect(formatValue(853.481, "currency")).toBe("R$853.48"); // a ticket keeps its cents
});

it("formats axis values compactly", () => {
  expect(formatAxis(1_200_000, "currency")).toBe("R$1.2M");
  expect(formatAxis(0.08, "percent")).toBe("8%");
});

it("KPIs shorten totals above a million", () => {
  expect(formatKpi(2142532718.56, "currency")).toBe("R$2.1B");
  expect(formatKpi(853.48, "currency")).toBe(formatValue(853.48, "currency"));
  expect(formatKpi(0.4045, "percent")).toBe("40.5%");
});
