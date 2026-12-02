// window.atlas.selfHosting: setting Atlas up on this computer at its first launch (a Self-hosted
// Atlas): the Esoteria sign-in kept apart, choosing Esoteria's cloud, running the installer and
// following it, the user's own Claude Code and Codex, and updating Atlas on this computer after the
// app updated itself. Main answers in main/self-hosting/.
import type {
  EngineUpdate,
  PlanName,
  PlanProgram,
  PlanStep,
  SetUp,
} from "../../shared/self-hosting";
import { edge, event, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Absent in the website, which runs on Esoteria's server alone. */
    selfHosting?: {
      /** Whether the user signed in with Esoteria on this computer and hasn't chosen where Atlas
       * works yet (a sign-in kept apart from the connection). */
      signedInWithEsoteria(): Promise<boolean>;
      /** Connects this computer to Esoteria's cloud with the kept sign-in; reopen Atlas after. */
      chooseCloud(): Promise<void>;
      /** How far setting Atlas up here got. */
      setUpNow(): Promise<SetUp>;
      /** Starts setting Atlas up here, or joins the run going; resolves with how it ended. */
      setUp(): Promise<SetUp>;
      /** Each change of how far it got; returns the unsubscribe. */
      onSetUp(listener: (state: SetUp) => void): () => void;
      /** Asks macOS to install Apple's command line tools, which it then offers in a box of its
       * own. */
      getAppleTools(): Promise<void>;
      /** Whether the plan's program is on this computer and signed in to the plan. */
      plan(name: PlanName): Promise<PlanProgram>;
      /** Installs the plan's program at the version Atlas pins. */
      installPlan(name: PlanName): Promise<PlanStep>;
      /** The program's own sign-in, which opens the browser; resolves once it ends. */
      signInPlan(name: PlanName): Promise<PlanStep>;
      /** Opens the sign-in going in the browser again. */
      openPlanSignIn(name: PlanName): Promise<void>;
      /** Stops the sign-in going. */
      cancelPlanSignIn(name: PlanName): Promise<void>;
      /** How updating Atlas on this computer to the app's version goes. */
      engineUpdateNow(): Promise<EngineUpdate>;
      /** Each change of it; returns the unsubscribe. */
      onEngineUpdate(listener: (state: EngineUpdate) => void): () => void;
      /** Try again on a failed update; returns once it has started. */
      updateEngineAgain(): Promise<void>;
      /** Not now on a failed update: Atlas goes on as it is until the next launch. */
      skipEngineUpdate(): Promise<void>;
    };
  }
}

export const selfHostingEdge = edge("selfHosting", {
  signedInWithEsoteria: invoke("atlas:self-hosting-signed-in"),
  chooseCloud: invoke("atlas:self-hosting-choose-cloud"),
  setUpNow: invoke("atlas:self-hosting-set-up-now"),
  setUp: invoke("atlas:self-hosting-set-up"),
  onSetUp: event("self-hosting:set-up"),
  getAppleTools: invoke("atlas:self-hosting-apple-tools"),
  plan: invoke("atlas:self-hosting-plan", 1),
  installPlan: invoke("atlas:self-hosting-install-plan", 1),
  signInPlan: invoke("atlas:self-hosting-sign-in-plan", 1),
  openPlanSignIn: invoke("atlas:self-hosting-open-plan-sign-in", 1),
  cancelPlanSignIn: invoke("atlas:self-hosting-cancel-plan-sign-in", 1),
  engineUpdateNow: invoke("atlas:self-hosting-engine-update-now"),
  onEngineUpdate: event("self-hosting:engine-update"),
  updateEngineAgain: invoke("atlas:self-hosting-update-engine-again"),
  skipEngineUpdate: invoke("atlas:self-hosting-skip-engine-update"),
});
