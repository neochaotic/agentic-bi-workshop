import { afterEach, expect, it, vi } from "vitest";
import { morph } from "./morph";

const start = vi.fn((update: () => void) => {
  update();
  return { ready: Promise.resolve(), finished: Promise.resolve() };
});

function setup(reduced: boolean, native: boolean) {
  start.mockClear();
  vi.stubGlobal("matchMedia", () => ({ matches: reduced }));
  Object.assign(document, { startViewTransition: native ? start : undefined });
  return { from: document.createElement("button"), to: document.createElement("button") };
}

afterEach(() => vi.unstubAllGlobals());

it("moves one name from the first element to the second, then clears it", async () => {
  const { from, to } = setup(false, true);
  morph(from, () => to);
  expect(from.style.viewTransitionName).toBeFalsy();
  expect(to.style.viewTransitionName).toMatch(/^morph-\d+$/);
  await Promise.resolve();
  expect(to.style.viewTransitionName).toBeFalsy();
});

it.each([[true, true], [false, false]])("only updates (reduced motion %s, native API %s)", (reduced, native) => {
  const { from, to } = setup(reduced, native);
  const update = vi.fn(() => to);
  morph(from, update);
  expect(update).toHaveBeenCalledOnce();
  expect(start).not.toHaveBeenCalled();
});
