// The fake engine's reads for the top bar's health line, as the engine answers them: why Atlas's AI
// model can't be called (model.health) and why its Chrome can't start (browser.health). What they
// say stays on the engine (`modelProblem`, `browserProblem`), none until a test sets one.
import type { FakeEngine } from "./fake-engine";

type HealthMethod = "model.health" | "browser.health";

/** These methods over `engine`'s fields. */
export function healthHandlers(engine: FakeEngine): Pick<FakeEngine["handlers"], HealthMethod> {
  return {
    "model.health": (_params, { answer }) => answer(engine.modelProblem),
    "browser.health": (_params, { answer }) => answer(engine.browserProblem),
  };
}
