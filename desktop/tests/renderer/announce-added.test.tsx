// "Added" is said only of a routine that was just added, never of one the page copy lacked.
import { act, render, renderHook, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Routine } from "../../src/renderer/api/routines";
import { useAnnounceAdded } from "../../src/renderer/app/routines/use-routine-changes";
import { ToastHost } from "../../src/renderer/components/toast";
import { clearUndo, runUndo } from "../../src/renderer/store/undo";
import { statuses } from "./open-main-window";

afterEach(() => clearUndo());

const r = (id: string, name: string) => ({ id, name, next: null }) as unknown as Routine;

describe("useAnnounceAdded", () => {
  it("never announces a routine in the first fresh read, and announces one added after it without an Undo button while keeping ⌘Z", async () => {
    render(<ToastHost />);
    const onUndo = vi.fn();
    const copy = [r("brief", "Morning brief")];
    const { result, rerender } = renderHook(
      ({ own, fresh }: { own: Routine[]; fresh: boolean }) => useAnnounceAdded(own, onUndo, fresh),
      { initialProps: { own: copy, fresh: false } },
    );
    const first = [...copy, r("pipeline", "Pipeline check")];
    rerender({ own: first, fresh: true });
    expect(statuses()).toEqual([]);
    expect(result.current[0]).toBeNull();

    const added = r("recap", "Friday recap");
    rerender({ own: [...first, added], fresh: true });
    expect(statuses()).toEqual(["Added Friday recap."]);
    expect(screen.queryByRole("button", { name: /^Undo/ })).toBeNull();
    expect(result.current[0]).toBe("recap");

    await act(() => runUndo());
    expect(onUndo).toHaveBeenCalledWith(added);
  });
});
