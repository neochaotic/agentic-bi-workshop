import { expect, it } from "vitest";
import { formatAxis, formatValue } from "./format";

it("formats metric values", () => {
  expect(formatValue(1234.5, "currency")).toBe("R$1,235");
  expect(formatValue(0.0834, "percent")).toBe("8.3%");
  expect(formatValue(1500, "number")).toBe("1,500");
  expect(formatValue(null, "number")).toBe("—");
});

it("formats axis values compactly", () => {
  expect(formatAxis(1_200_000, "currency")).toBe("R$1.2M");
  expect(formatAxis(0.08, "percent")).toBe("8%");
});
