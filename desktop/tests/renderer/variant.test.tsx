// Taste sets (FIX-SPEC-R5 R30): a build that is not packaged shows a kept "b" or "c"; a packaged
// build is "a" whatever is kept, and keeps nothing.
import { afterEach, expect, it, vi } from "vitest";
import { setVariant, variant } from "../../src/renderer/lib/variant";

afterEach(() => vi.unstubAllEnvs());

it("a build that is not packaged shows the kept variant", () => {
  vi.stubEnv("DEV", true);
  expect(variant("needs")).toBe("a");
  setVariant("needs", "b");
  expect(variant("needs")).toBe("b");
  setVariant("needs", "a");
  expect(variant("needs")).toBe("a");
});

it("a packaged build is always a, and keeps nothing", () => {
  vi.stubEnv("DEV", true);
  setVariant("home", "b");
  vi.stubEnv("DEV", false);
  expect(variant("home")).toBe("a");
  setVariant("home", "c");
  vi.stubEnv("DEV", true);
  expect(variant("home")).toBe("b");
});

it("a build that is not packaged also shows a kept d (R60); packaged, still a", () => {
  vi.stubEnv("DEV", true);
  setVariant("needs", "d");
  expect(variant("needs")).toBe("d");
  vi.stubEnv("DEV", false);
  expect(variant("needs")).toBe("a");
  vi.stubEnv("DEV", true);
  setVariant("needs", "a");
});
