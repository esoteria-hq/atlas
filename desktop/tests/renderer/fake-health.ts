// The fake engine's reads for the top bar's health line: model.health and browser.health, none
// until set; browser.health names where Atlas browses as screen.state does.
import type { FakeEngine } from "./fake-engine";

type HealthMethod = "model.health" | "browser.health";

export function healthHandlers(engine: FakeEngine): Pick<FakeEngine["handlers"], HealthMethod> {
  return {
    "model.health": (_params, { answer }) => answer(engine.modelProblem),
    "browser.health": (_params, { answer }) =>
      answer({
        ...engine.browserProblem,
        ...(engine.cloud.browser ? { browser: engine.cloud.browser } : {}),
      }),
  };
}
