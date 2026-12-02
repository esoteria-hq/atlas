// window.atlas.selfHosting as main answers it (main/self-hosting/), driven by a test: the Esoteria
// sign-in kept apart, the installer's progress told step by step and how it ends, the user's own
// Claude Code and Codex, each install and sign-in ending when the test says, and updating Atlas on
// this computer after the app updated, as the test tells it.
import type { AtlasBridge } from "../../src/preload/bridge";
import type {
  EngineUpdate,
  PlanName,
  PlanProgram,
  PlanStep,
  SetUp,
} from "../../src/shared/self-hosting";

type Bridge = NonNullable<AtlasBridge["selfHosting"]>;

export class FakeSelfHosting {
  /** Whether the user signed in with Esoteria here before choosing where Atlas works. */
  signedIn = false;
  /** Each plan's program on this computer, as its own status says. */
  readonly plans: Record<PlanName, PlanProgram> = { claude: "signed-in", chatgpt: "missing" };
  /** How many times the window started the installer, chose the cloud, asked for Apple's tools. */
  runs = 0;
  cloudChosen = 0;
  appleTools = 0;
  /** The plans whose sign-in page the window opened again, and whose sign-in it stopped. */
  readonly openedAgain: PlanName[] = [];
  readonly cancelled: PlanName[] = [];
  /** How many times the window pressed Try again and Not now on a failed update. */
  updatesAgain = 0;
  updatesPutOff = 0;
  private state: SetUp = { phase: "idle" };
  private update: EngineUpdate = { phase: "none" };
  private readonly updateListeners = new Set<(state: EngineUpdate) => void>();
  private readonly listeners = new Set<(state: SetUp) => void>();
  private ended: ((state: SetUp) => void) | null = null;
  private readonly installing = new Map<PlanName, (step: PlanStep) => void>();
  private readonly signingIn = new Map<PlanName, (step: PlanStep) => void>();

  /** The installer moved, as main tells the window; a done or failed one ends the run. */
  says(state: SetUp): void {
    this.state = state;
    for (const listener of [...this.listeners]) listener(state);
    if (state.phase === "done" || state.phase === "failed") {
      this.ended?.(state);
      this.ended = null;
    }
  }

  /** Updating Atlas on this computer moved, as main tells the window. */
  updates(state: EngineUpdate): void {
    this.update = state;
    for (const listener of [...this.updateListeners]) listener(state);
  }

  /** The install of `name`'s program ended. */
  installed(name: PlanName, step: PlanStep = "done"): void {
    if (step === "done") this.plans[name] = "signed-out";
    this.installing.get(name)?.(step);
    this.installing.delete(name);
  }

  /** The user finished (or didn't) the program's sign-in in the browser. */
  signInEnds(name: PlanName, step: PlanStep = "done"): void {
    if (step === "done") this.plans[name] = "signed-in";
    this.signingIn.get(name)?.(step);
    this.signingIn.delete(name);
  }

  isInstalling(name: PlanName): boolean {
    return this.installing.has(name);
  }

  isSigningIn(name: PlanName): boolean {
    return this.signingIn.has(name);
  }

  readonly bridge: Bridge = {
    signedInWithEsoteria: async () => this.signedIn,
    chooseCloud: async () => {
      this.cloudChosen += 1;
    },
    setUpNow: async () => this.state,
    setUp: () => {
      this.runs += 1;
      const ended = new Promise<SetUp>((resolve) => {
        this.ended = resolve;
      });
      this.says({ phase: "running", step: null });
      return ended;
    },
    onSetUp: (listener) => {
      this.listeners.add(listener);
      return () => this.listeners.delete(listener);
    },
    getAppleTools: async () => {
      this.appleTools += 1;
    },
    plan: async (name) => this.plans[name],
    installPlan: (name) => new Promise((resolve) => this.installing.set(name, resolve)),
    signInPlan: (name) => new Promise((resolve) => this.signingIn.set(name, resolve)),
    openPlanSignIn: async (name) => {
      this.openedAgain.push(name);
    },
    cancelPlanSignIn: async (name) => {
      this.cancelled.push(name);
      this.signInEnds(name, "cancelled");
    },
    engineUpdateNow: async () => this.update,
    onEngineUpdate: (listener) => {
      this.updateListeners.add(listener);
      return () => this.updateListeners.delete(listener);
    },
    updateEngineAgain: async () => {
      this.updatesAgain += 1;
    },
    skipEngineUpdate: async () => {
      this.updatesPutOff += 1;
      this.updates({ phase: "none" });
    },
  };
}
