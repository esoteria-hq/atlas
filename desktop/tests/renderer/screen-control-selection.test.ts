// Late control receipts belong to the task that asked, even when its chat stays open.
import { expect, it, vi } from "vitest";
import type { EngineClient } from "../../src/renderer/api";
import { createScreen } from "../../src/renderer/store/screen";
import { createSidePane } from "../../src/renderer/store/side-pane";

for (const action of ["takeOver", "handBack"] as const) {
  for (const outcome of ["returned", "failed"] as const) {
    it(`ignores ${action}'s late ${outcome} receipt after selecting another task`, async () => {
      let finish!: (value: unknown) => void;
      let fail!: (error: Error) => void;
      const once = vi.fn(
        () =>
          new Promise((resolve, reject) => {
            finish = resolve;
            fail = reject;
          }),
      );
      const engine = {
        on: () => () => undefined,
        onState: () => () => undefined,
        // Taking over and handing back change something; how the asks ended is a read.
        once,
        request: async () => ({ endings: [] }),
      } as unknown as EngineClient;
      const screen = createScreen(engine, createSidePane());
      screen.follow("chat");
      screen.signIn("chat", "task-a");
      const pending = screen[action]();
      screen.signIn("chat", "task-b");
      const selected = screen.$screen.get();
      if (outcome === "returned")
        finish({ holder: "rep", task_id: "task-a", continuation: "queued" });
      else fail(new Error("Task A's control failed"));
      await pending;
      expect(screen.$screen.get()).toEqual(selected);
      screen.stop();
    });
  }
}
