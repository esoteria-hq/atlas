// A verify-atlas run: the app started unpackaged with `--atlas-verify`, which alone offers the
// test-only `window.atlas.verify` calls; a packaged release never offers them.
import { app, type Menu } from "electron";
import { answer } from "./answer";
import type { Channel } from "../preload/edge";
import { verifyEdge } from "../preload/edges/verify";
import type { CapsuleState, CapsuleView, PressOutcome } from "../preload/bridge";

export const VERIFY_SWITCH = "--atlas-verify";

export interface VerifyCapsule {
  show(view: CapsuleView): void;
  /** A verify call is a press the user started: it opens the capsule, then is over. */
  pressOpen?(): void;
  pressOver?(): void;
  /** A press went down (a bead's view starts its timing here, as a key's press would). */
  pressed?(): void;
  /** Tells Atlas's window the key is down or up, as a press over it does. */
  pressing?(down: boolean): void;
  /** Tells Atlas's window the capsule holds the words or not, as questions standing do. */
  holds?(on: boolean): void;
  inspect(): CapsuleState;
}

export const isVerifyRun = (argv: readonly string[] = process.argv): boolean =>
  !app.isPackaged && argv.includes(VERIFY_SWITCH);

const { say, capsuleShow, capsuleState, capsulePressing, capsuleHolds, menuItem } =
  verifyEdge.channels;
/** The channels main answers only on a verify run: off one the window builds no
 * window.atlas.verify, so it never asks on them (main/answer.ts, answeredAll). */
export const ONLY_ON_A_VERIFY_RUN: readonly Channel[] = [
  say,
  capsuleShow,
  capsuleState,
  capsulePressing,
  capsuleHolds,
  menuItem,
];

/** On a verify run, chooses an item of the app menu `menu` builds, by its id, as a click on it
 * would: the menu bar is the Mac's alone and out of the driver's reach, so this is how a run
 * reaches Help's items. Answers sent with the choice go to `answering`, which hands them to the
 * next debug report's dialogs and resolves with what came of it; null when it can't read them. */
export function serveVerifyMenu(
  menu: () => Menu,
  answering: (answers: unknown) => Promise<string> | null,
  argv: readonly string[] = process.argv,
): void {
  if (!isVerifyRun(argv)) return;
  answer(verifyEdge, {
    menuItem: async (_event, id: unknown, answers: unknown) => {
      const item = typeof id === "string" ? menu().getMenuItemById(id) : null;
      if (!item) return false;
      const came = answers === undefined ? null : answering(answers);
      if (answers !== undefined && !came) throw new Error("The dialogs' answers aren't readable");
      // eslint-disable-next-line @typescript-eslint/no-unsafe-call -- Electron types MenuItem.click as Function; a click takes no arguments
      item.click();
      return came ? await came : true;
    },
  });
}

/** Where a verify run's harness put the stand-in helper Atlas keeps running for its keys. */
export const VERIFY_HELPER_ENV = "ATLAS_VERIFY_HELPER";

/** The stand-in helper's path on a verify run that names one; null otherwise, and always on a
 * packaged release, whatever its environment says. */
export function verifyHelper(
  argv: readonly string[] = process.argv,
  env: NodeJS.ProcessEnv = process.env,
): string | null {
  if (!isVerifyRun(argv)) return null;
  return env[VERIFY_HELPER_ENV] || null;
}

/** Answers the preload's ask whether this is a verify run, before any window loads; on one, hands
 * the words said through the bridge to `say`, and the capsule's views to `capsule`. */
export function serveVerifyRun(
  say: (words: string, expectedApp?: string) => Promise<PressOutcome>,
  argv: readonly string[] = process.argv,
  capsule?: VerifyCapsule,
): void {
  const on = isVerifyRun(argv);
  answer(verifyEdge, {
    on: () => on,
  });
  if (!on) return;
  answer(verifyEdge, {
    say: (_event, words: unknown, expectedApp: unknown) => {
      if (expectedApp !== undefined && (typeof expectedApp !== "string" || !expectedApp.trim()))
        throw new Error("Expected app must be a non-empty name");
      return say(String(words), expectedApp);
    },
  });
  if (!capsule) return;
  answer(verifyEdge, {
    capsuleShow: async (_event, view: CapsuleView) => {
      if (view.kind === "listening" && view.bead) capsule.pressed?.();
      if (view.kind === "hidden") capsule.pressOver?.();
      else capsule.pressOpen?.();
      capsule.show(view);
      return capsule.inspect();
    },
    capsuleState: async () => capsule.inspect(),
    capsulePressing: async (_event, down: unknown) => {
      capsule.pressing?.(down === true);
    },
    capsuleHolds: async (_event, on: unknown) => {
      capsule.holds?.(on === true);
    },
  });
}
