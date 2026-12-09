// Onboarding and the permissions behind it (old Atlas apps/desktop/src/main/permission-ipc.ts).
import { app } from "electron";
import { answer } from "./answer";
import { onboardingEdge } from "../preload/edges/onboarding";
import { grantsEdge } from "../preload/edges/grants";
import { GRANT_KEYS, type GrantKey } from "../preload/bridge";
import { type DesktopState, readDesktopState, writeDesktopState } from "./desktop-state";
import {
  askGrant,
  type GrantPorts,
  isHelperSwitch,
  lapsed,
  openGrantSettings,
  readGrants,
  rememberedAfter,
  withAllowed,
} from "./grants";
import { showLostGrants } from "./windows";
import type { Helper, ScreenRecordingObservation } from "./helper/commands";

export const LAPSE_CHECK_MS = 4_000;
/** Mac login-at-boot starts launch before WindowServer and tccd settle; wait longer before the
 * first lapse check so boot-time helper reads don't pull the hidden window forward falsely. */
export const LOGIN_LAPSE_CHECK_MS = 15_000;
/** Settle window before confirming a newly lost helper switch (`accessibility`, `input_monitoring`,
 * `screen_recording`), guarding against transient boot or Squirrel relaunch TCC attribution lag. */
export const CONFIRM_LAPSE_MS = 2_500;
/** Coming back to the window checks again, at most this often. */
const RECHECK_MS = 60_000;

export const initialLapseDelayMs = (openedAtLogin: boolean): number =>
  openedAtLogin ? LOGIN_LAPSE_CHECK_MS : LAPSE_CHECK_MS;

export interface OnboardingPorts {
  grants: GrantPorts;
  state: { read(): DesktopState; write(state: DesktopState): void };
  onOnboarded(): void;
  showLostGrants(): void;
}

export function createOnboarding(ports: OnboardingPorts) {
  let state = ports.state.read();
  let lost: GrantKey[] = [];
  let screenRecording: { allowed: boolean; authoritative: boolean; order: number } | null = null;
  let observation = 0;
  let checkOrder = 0;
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
    /** On a Mac that finished onboarding: the permissions lost since they were allowed; a lost one
     * stays lost until it is back on or the user lets it go with Not now. Newly lost helper
     * switches are confirmed across a second independent read after `CONFIRM_LAPSE_MS` so transient
     * boot or update-relaunch TCC lag never triggers a false takeover. */
    async checkForLost() {
      if (!state.onboarded || ports.grants.platform !== "darwin") return;
      const myCheck = ++checkOrder;
      const first = await read();
      if (myCheck !== checkOrder) return;
      const firstLost = lapsed(state.grantsSeen, first);
      const unconfirmed = firstLost.filter(
        (key) =>
          isHelperSwitch(key) &&
          !lost.includes(key) &&
          !(
            key === "screen_recording" &&
            screenRecording?.authoritative &&
            !screenRecording.allowed
          ),
      );
      let finalNow = first;
      if (unconfirmed.length > 0) {
        await ports.grants.wait(CONFIRM_LAPSE_MS);
        if (myCheck !== checkOrder) return;
        finalNow = await read();
        if (myCheck !== checkOrder) return;
      }
      const next = lapsed(state.grantsSeen, finalNow);
      const seen = withAllowed(state.grantsSeen, finalNow);
      if (seen.length !== state.grantsSeen.length) remember({ grantsSeen: seen });
      reportLost(next);
    },
    /** Not now on Let Atlas back in: the ones still off are let go, so they aren't told again. */
    async letLostGo() {
      checkOrder += 1;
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
  openedAtLogin = false,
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
    setTimeout(check, initialLapseDelayMs(openedAtLogin));
  });
}
