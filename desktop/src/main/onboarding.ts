// Onboarding and the permissions behind it (old Atlas apps/desktop/src/main/permission-ipc.ts):
// the window reads and asks for each permission through main; finishing onboarding is
// remembered on this computer and starts Dictate. Once onboarded, a Mac whose permissions macOS
// took away since they were allowed opens the window on Let Atlas back in: checked at launch,
// and again whenever the rep comes back to Atlas's window.
import { app } from "electron";
import { answer } from "./answer";
import { onboardingEdge } from "../preload/edges/onboarding";
import { grantsEdge } from "../preload/edges/grants";
import { GRANT_KEYS, type GrantKey } from "../preload/bridge";
import { type DesktopState, readDesktopState, writeDesktopState } from "./desktop-state";
import {
  askGrant,
  type GrantPorts,
  lapsed,
  openGrantSettings,
  readGrants,
  rememberedAfter,
  withAllowed,
} from "./grants";
import { showLostGrants } from "./windows";
import type { Helper, ScreenRecordingObservation } from "./helper/commands";

/** Long enough for the helper to start and the window to load. */
const LAPSE_CHECK_MS = 4_000;
/** Coming back to the window checks again, at most this often. */
const RECHECK_MS = 60_000;

export interface OnboardingPorts {
  grants: GrantPorts;
  state: { read(): DesktopState; write(state: DesktopState): void };
  /** Onboarding finished: Dictate may ask for its key. */
  onOnboarded(): void;
  /** Bring the window forward on Let Atlas back in. */
  showLostGrants(): void;
}

/** What the window asks main about onboarding and permissions, over this computer's state. */
export function createOnboarding(ports: OnboardingPorts) {
  let state = ports.state.read();
  let lost: GrantKey[] = [];
  let screenRecording: { allowed: boolean; authoritative: boolean; order: number } | null = null;
  let observation = 0;
  // Kept in memory even when the file can't be written, so a read or a finish never fails on it.
  const remember = (change: Partial<DesktopState>) => {
    state = { ...state, ...change };
    try {
      ports.state.write(state);
    } catch {
      // The next launch reads what was last written.
    }
  };
  const reportLost = (next: GrantKey[]) => {
    const newlyLost = next.some((key) => !lost.includes(key));
    lost = next;
    if (newlyLost) ports.showLostGrants();
  };
  // Order reads when they start: an older answer cannot undo newer evidence, and an unknown
  // answer cannot restore a grant that a capture or permission read found missing.
  const read = async (keys?: readonly GrantKey[]) => {
    const began = ++observation;
    const now = await readGrants(ports.grants, keys);
    if (now.screen_recording !== "unknown") {
      if (!screenRecording || began > screenRecording.order)
        screenRecording = {
          allowed: now.screen_recording === "granted",
          authoritative: true,
          order: began,
        };
    }
    if (
      screenRecording &&
      (!keys || keys.includes("screen_recording")) &&
      (now.screen_recording !== "unknown" || !screenRecording.allowed)
    )
      now.screen_recording = screenRecording.allowed ? "granted" : "prompt";
    return now;
  };
  return {
    observeScreenRecording(value: ScreenRecordingObservation) {
      if (ports.grants.platform !== "darwin") return;
      if (
        value.source === "preflight" &&
        screenRecording?.authoritative &&
        !screenRecording.allowed
      )
        return;
      screenRecording = {
        allowed: value.allowed,
        authoritative: value.source === "capture",
        order: ++observation,
      };
      if (value.allowed) {
        if (!state.grantsSeen.includes("screen_recording"))
          remember({ grantsSeen: [...state.grantsSeen, "screen_recording"] });
        lost = lost.filter((key) => key !== "screen_recording");
      } else if (state.onboarded && state.grantsSeen.includes("screen_recording")) {
        reportLost([...lost.filter((key) => key !== "screen_recording"), "screen_recording"]);
      }
    },
    /** Reads each permission in `keys` (every one when none are named; the rest say unknown);
     * every one allowed is remembered, to notice if macOS takes it. */
    async grants(keys?: readonly GrantKey[]) {
      const now = await read(keys);
      const seen = withAllowed(state.grantsSeen, now);
      if (seen.length !== state.grantsSeen.length) remember({ grantsSeen: seen });
      return now;
    },
    ask: (key: GrantKey) => askGrant(ports.grants, key),
    openSettings: (key: GrantKey) => openGrantSettings(ports.grants, key),
    lost: () => lost,
    isFinished: () => state.onboarded,
    /** Remembers onboarding finished and starts Dictate; once only. */
    finish() {
      if (state.onboarded) return;
      remember({ onboarded: true });
      ports.onOnboarded();
    },
    /** On a Mac that finished onboarding: the permissions lost since they were allowed. A lost one
     * stays lost, launch after launch (Reopen Atlas is one), until it is back on or the user lets
     * it go with Not now; dropping it at once hid rows still off (live 2026-11-06). */
    async checkForLost() {
      if (!state.onboarded || ports.grants.platform !== "darwin") return;
      const now = await read();
      const next = lapsed(state.grantsSeen, now);
      const seen = withAllowed(state.grantsSeen, now);
      if (seen.length !== state.grantsSeen.length) remember({ grantsSeen: seen });
      reportLost(next);
    },
    /** Not now on Let Atlas back in: the ones still off are let go, so they aren't told again. */
    async letLostGo() {
      const now = await read();
      lost = [];
      remember({ grantsSeen: rememberedAfter(state.grantsSeen, now) });
    },
  };
}

/** Serves the window's onboarding and permission calls; call once, at launch. Each answer waits
 * for this computer's state to be read: another program holding the file at launch (Windows)
 * never makes an onboarded computer look new, and a permission read then never writes over the
 * state. Starts Dictate on a computer that already finished onboarding, and checks for lost
 * permissions soon after and whenever the user comes back to the window. */
export function startOnboarding(
  grants: GrantPorts,
  onOnboarded: () => void,
  observations: Pick<Helper, "onScreenRecording">,
): void {
  const ready = readDesktopState().then((saved) =>
    createOnboarding({
      grants,
      state: { read: () => saved, write: (state) => writeDesktopState(state) },
      onOnboarded,
      showLostGrants,
    }),
  );
  const unsubscribe = observations.onScreenRecording(
    (value) => void ready.then((onboarding) => onboarding.observeScreenRecording(value)),
  );
  app.once("will-quit", unsubscribe);
  answer(grantsEdge, {
    read: async (_event, keys?: readonly GrantKey[]) =>
      (await ready).grants(
        Array.isArray(keys) ? GRANT_KEYS.filter((key) => keys.includes(key)) : undefined,
      ),
    ask: async (_event, key: GrantKey) => (await ready).ask(key),
    openSettings: async (_event, key: GrantKey) => (await ready).openSettings(key),
    lost: async () => (await ready).lost(),
    letLostGo: async () => (await ready).letLostGo(),
  });
  answer(onboardingEdge, {
    isFinished: async () => (await ready).isFinished(),
    finish: async () => (await ready).finish(),
  });
  void ready.then((onboarding) => {
    let checkedAt = 0;
    const check = () => {
      checkedAt = Date.now();
      void onboarding.checkForLost();
    };
    app.on("browser-window-focus", () => {
      if (Date.now() - checkedAt >= RECHECK_MS) check();
    });
    if (!onboarding.isFinished()) return;
    onOnboarded();
    setTimeout(check, LAPSE_CHECK_MS);
  });
}
