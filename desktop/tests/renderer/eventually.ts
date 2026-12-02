// vitest's `vi.waitFor` with the renderer tests' shared wait: it gives up when Testing Library's
// `findBy…` and `waitFor` do (`configure` in dom-setup.ts), not after its own one second.
import { getConfig } from "@testing-library/react";
import { vi } from "vitest";

/** Calls `callback` until it stops throwing, as `vi.waitFor` does (a fake clock moves on between
 * tries); `timeout` only for something that comes less often than the shared wait. */
export function eventually<T>(
  callback: () => T | Promise<T>,
  options: { timeout?: number; interval?: number } = {},
): Promise<T> {
  return vi.waitFor(callback, { timeout: getConfig().asyncUtilTimeout, ...options });
}
