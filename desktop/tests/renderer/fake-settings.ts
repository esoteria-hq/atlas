// Fakes behind Settings, as the engine would answer them, and main's update state; every change is
// kept.
import type { UpdateState } from "../../src/preload/bridge";
import type { AccountApi, Device, SettingsRead } from "../../src/renderer/api/settings";

export class FakeSettings {
  /** Every change asked for, in order. */
  readonly calls: string[] = [];
  /** True makes every read and change fail, as when Atlas can't be reached. */
  failing = false;
  settings: SettingsRead = { morningBrief: true, exports: true };
  name = "Dana Whitfield";
  devices: Device[] = [];
  /** What Forget everything deletes. */
  sessions = 12;

  get sources(): Partial<AccountApi> {
    const fail = () => {
      if (this.failing) throw new Error("Atlas can't be reached");
    };
    return {
      rep: async () => ({ name: this.name, addresses: [] }),
      settings: async () => {
        fail();
        return this.settings;
      },
      setMorningBrief: async (on) => {
        this.calls.push(`morning brief ${on ? "on" : "off"}`);
        fail();
        this.settings = { ...this.settings, morningBrief: on };
      },
      renameRep: async (name) => {
        this.calls.push(`rename ${name}`);
        fail();
        this.name = name;
      },
      devices: async () => {
        fail();
        return this.devices;
      },
      signOut: async () => {
        this.calls.push("sign out");
        fail();
      },
      exportData: async () => {
        this.calls.push("export");
        fail();
        return new TextEncoder().encode("{}");
      },
      forgetEverything: async () => {
        this.calls.push("forget");
        fail();
        return { sessions: this.sessions, memory: true, kept_left_out: 2 };
      },
      clearGlances: async () => {
        this.calls.push("clear glances");
        fail();
        return 4;
      },
    };
  }
}

/** This build: 0.4.2, which can't check for updates or install one. */
export const NO_UPDATER: UpdateState = {
  current: "0.4.2",
  latest: null,
  available: false,
  tooOld: false,
  tooOldBecause: null,
  checks: false,
  canUpdate: false,
  phase: "idle",
  channel: "stable",
  progress: null,
  error: null,
  minVersion: null,
  currentBuild: null,
  targetBuild: null,
  latestNotes: null,
  currentNotes: null,
  justUpdated: false,
  moveRequired: false,
};

/** Main's update state behind the bridge, and the installs asked for. */
export class FakeUpdates {
  installs = 0;
  stopAndInstalls = 0;
  moves = 0;
  /** What an install answers: null once it is under way, else why not. */
  refusal: string | null = null;
  /** What moveToApplications answers: null once moving, else why not. */
  moveRefusal: string | null = null;
  private listeners = new Set<(state: UpdateState) => void>();

  constructor(public state: UpdateState = NO_UPDATER) {}

  /** Main pushes a new state. */
  push(state: UpdateState) {
    this.state = state;
    for (const listener of this.listeners) listener(state);
  }

  get bridge() {
    return {
      updates: {
        check: async () => undefined,
        onPrepare: () => () => undefined,
        prepared: () => undefined,
        state: async () => this.state,
        onState: (listener: (state: UpdateState) => void) => {
          this.listeners.add(listener);
          return () => this.listeners.delete(listener);
        },
        install: async () => {
          this.installs += 1;
          return this.refusal;
        },
        stopAndInstall: async () => {
          this.stopAndInstalls += 1;
          return this.refusal;
        },
        moveToApplications: async () => {
          this.moves += 1;
          return this.moveRefusal;
        },
      },
    };
  }
}
