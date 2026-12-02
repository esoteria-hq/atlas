// A stuck card's own Screen is stopped as the card goes and started again if React shows the card
// again (strict mode mounts it twice): after `start`, opening the pane shows the Screen again.
import { expect, it } from "vitest";
import type { EngineClient } from "../../src/renderer/api";
import { createScreen } from "../../src/renderer/store/screen";
import { createSidePane, SCREEN_ITEM } from "../../src/renderer/store/side-pane";

const engine = {
  on: () => () => undefined,
  onState: () => () => undefined,
  request: () => new Promise(() => undefined),
} as unknown as EngineClient;

it("follows its pane again once started after a stop", () => {
  const pane = createSidePane();
  const screen = createScreen(engine, pane);
  screen.follow("job-1");

  screen.stop();
  screen.start();
  pane.open("job-1", SCREEN_ITEM);

  expect(screen.$screen.get().showing).toBe(true);
});
