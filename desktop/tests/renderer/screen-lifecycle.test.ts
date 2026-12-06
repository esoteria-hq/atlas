// The Screen shows the cloud computer's lifecycle as the engine says it (`computer.update`'s
// `lifecycle`, one declared set), the same in every window following the computer.
import { expect, it } from "vitest";
import type { ComputerUpdatePayload } from "../../src/contract/generated";
import type { EngineClient } from "../../src/renderer/api";
import { routeWords, stageWords } from "../../src/renderer/app/screen/screen-words";
import { createScreen } from "../../src/renderer/store/screen";
import { createSidePane } from "../../src/renderer/store/side-pane";

function following() {
  let told: (event: { session_id: string; payload: ComputerUpdatePayload }) => void = () =>
    undefined;
  const engine = {
    on: (name: string, handler: typeof told) => {
      if (name === "computer.update") told = handler;
      return () => undefined;
    },
    onState: () => () => undefined,
    request: async () => ({ endings: [] }),
  } as unknown as EngineClient;
  const screen = createScreen(engine, createSidePane());
  screen.follow("chat");
  const update = (payload: Partial<ComputerUpdatePayload>) =>
    told({
      session_id: "chat",
      payload: { state: "ready", text: "", ...payload } as ComputerUpdatePayload,
    });
  return { screen, update };
}

it("shows the stage the engine's lifecycle says, whatever the chat's own state", () => {
  const { screen, update } = following();

  update({ state: "waiting_for_turn", text: "Waiting…", lifecycle: "sleeping" });

  expect(screen.$screen.get().lifecycle).toBe("sleeping");
  expect(stageWords(screen.$screen.get().lifecycle)).toBe("Sleeping");
  expect(routeWords(screen.$screen.get())).toBeNull();
  screen.stop();
});

it("reads the stage from the state an engine from before the lifecycle sends", () => {
  const { screen, update } = following();

  update({ state: "recovering", text: "Getting your computer ready…" });
  expect(screen.$screen.get().lifecycle).toBe("recovering");

  update({ state: "rep_has_control", text: "You have the cloud computer" });
  expect(screen.$screen.get().lifecycle).toBe("ready");
  expect(routeWords(screen.$screen.get())).toBe("Browsing from the cloud");
  screen.stop();
});
