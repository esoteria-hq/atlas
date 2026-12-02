// R57: "Added" is said only of a routine that was just added. The baseline is the first list read
// from the engine after the page opened, never the page copy a reload draws first.
import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Routine } from "../../src/renderer/api/routines";
import { useAnnounceAdded } from "../../src/renderer/app/routines/use-routine-changes";

const toasts = vi.hoisted(() => [] as string[]);
vi.mock("../../src/renderer/components/toast", async (real) => ({
  ...(await real<typeof import("../../src/renderer/components/toast")>()),
  toastWithUndo: (words: string) => void toasts.push(words),
}));

const r = (id: string, name: string) => ({ id, name, next: null }) as unknown as Routine;

describe("useAnnounceAdded", () => {
  it("never announces a routine in the first fresh read, and announces one added after it", () => {
    const copy = [r("brief", "Morning brief")];
    const { result, rerender } = renderHook(
      ({ own, fresh }: { own: Routine[]; fresh: boolean }) =>
        useAnnounceAdded(own, () => undefined, fresh),
      { initialProps: { own: copy, fresh: false } },
    );
    // The first fresh read holds Pipeline check, which the copy lacked: no toast, no flash.
    const first = [...copy, r("pipeline", "Pipeline check")];
    rerender({ own: first, fresh: true });
    expect(toasts).toEqual([]);
    expect(result.current[0]).toBeNull();
    // A later read adds Friday recap: said, with its flash.
    rerender({ own: [...first, r("recap", "Friday recap")], fresh: true });
    expect(toasts).toEqual(["Added Friday recap."]);
    expect(result.current[0]).toBe("recap");
  });
});
