// window.atlas.selfHosting as main answers it (main/self-hosting/), driven by a test.
import type { AtlasBridge } from "../../src/preload/bridge";
import type {
  EngineUpdate,
  PlanName,
  PlanProgram,
  PlanStep,
  SetUp,
  SignInFolder,
  SignInHere,
} from "../../src/shared/self-hosting";

type Bridge = NonNullable<AtlasBridge["selfHosting"]>;

export class FakeSelfHosting {
  /** Each plan's program on this computer, as its own status says. */
  readonly plans: Record<PlanName, PlanProgram> = { claude: "signed-in", chatgpt: "missing" };
  /** How many times the window started the installer and asked for Apple's tools. */
  runs = 0;
  appleTools = 0;
  /** The plans whose sign-in page the window opened again, and whose sign-in it stopped. */
  readonly openedAgain: PlanName[] = [];
  readonly cancelled: PlanName[] = [];
  /** Each sign-in the window started, and the folder it signs in to. */
  readonly signIns: [PlanName, SignInFolder][] = [];
  /** Each CLI update requested through `updatePlan`, and its outcome. */
  readonly planUpdates: PlanName[] = [];
  planUpdateEnds: PlanStep = "done";
  onPlanUpdate: ((name: PlanName) => void) | null = null;
  /** How many times the window pressed Try again and Not now on a failed update. */
  updatesAgain = 0;
  updatesPutOff = 0;
  /** Whether the app's Atlas is the one set up here, so Sign in on this computer is offered; how
   * many times the window pressed it, and how each ends. */
  signsInHere = false;
  signedInHere = 0;
  signInHereEnds: SignInHere = "signed-in";
  private state: SetUp = { phase: "idle" };
  private update: EngineUpdate = { phase: "none" };
  private readonly updateListeners = new Set<(state: EngineUpdate) => void>();
  private readonly listeners = new Set<(state: SetUp) => void>();
  private ended: ((state: SetUp) => void) | null = null;
  private readonly installing = new Map<
    PlanName,
    { going: Promise<PlanStep>; end: (step: PlanStep) => void }
  >();
  private readonly signingIn = new Map<
    PlanName,
    { folder: SignInFolder; end: (step: PlanStep) => void }
  >();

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
    this.installing.get(name)?.end(step);
    this.installing.delete(name);
  }

  /** The user finished (or didn't) the program's sign-in in the browser. */
  signInEnds(name: PlanName, step: PlanStep = "done"): void {
    const signing = this.signingIn.get(name);
    if (step === "done" && signing?.folder !== "atlas") this.plans[name] = "signed-in";
    signing?.end(step);
    this.signingIn.delete(name);
  }

  isInstalling(name: PlanName): boolean {
    return this.installing.has(name);
  }

  isSigningIn(name: PlanName): boolean {
    return this.signingIn.has(name);
  }

  readonly bridge: Bridge = {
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
    installPlan: (name) => {
      const sharing = this.installing.get(name);
      if (sharing) return sharing.going;
      let end: (step: PlanStep) => void = () => {};
      const going = new Promise<PlanStep>((resolve) => {
        end = resolve;
      });
      this.installing.set(name, { going, end });
      return going;
    },
    updatePlan: async (name) => {
      this.planUpdates.push(name);
      this.onPlanUpdate?.(name);
      return this.planUpdateEnds;
    },
    signInPlan: (name, folder = "program") => {
      this.signIns.push([name, folder]);
      return new Promise((end) => this.signingIn.set(name, { folder, end }));
    },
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
    signsInHere: async () => this.signsInHere,
    signInHere: async () => {
      this.signedInHere += 1;
      return this.signInHereEnds;
    },
  };
}
