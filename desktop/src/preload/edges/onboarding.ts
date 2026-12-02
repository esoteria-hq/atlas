// window.atlas.onboarding: whether the first-run setup is done. Main answers in
// main/onboarding.ts (`startOnboarding`).
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    onboarding: {
      isFinished(): Promise<boolean>;
      /** Remembers it finished, and starts Dictate. */
      finish(): Promise<void>;
    };
  }
}

export const onboardingEdge = edge("onboarding", {
  isFinished: invoke("atlas:onboarding"),
  finish: invoke("atlas:onboarding-finish"),
});
