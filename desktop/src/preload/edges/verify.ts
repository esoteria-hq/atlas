// window.atlas.verify: a verify-atlas run's alone, never on a user's Atlas. Main answers in
// main/verify-run.ts (`serveVerifyRun`).
import type { AtlasBridge } from "../bridge";
import type { CapsuleState, CapsuleView, PressOutcome } from "../capsule";
import { custom, edge, invoke, sync } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** On a verify-atlas run alone (main/verify-run.ts); never on a user's Atlas. */
    verify?: {
      /** A finished Compose press over Atlas, or captured over this expected front app. */
      say(words: string, expectedApp?: string): Promise<PressOutcome>;
      /** The capsule window shows `view`, as a press would show it (FIX-SPEC-PILL P0). */
      capsuleShow(view: CapsuleView): Promise<CapsuleState>;
      /** The capsule window as it stands: read only. */
      capsuleState(): Promise<CapsuleState>;
      /** As if the Compose key went down (true) or up (false) over Atlas's window: the same message
       * a press sends (P12). */
      capsulePressing(down: boolean): Promise<void>;
      /** As if questions stood in the capsule (true) or left (false): the same message main sends
       * the window while the capsule holds the words (P-R199 c). */
      capsuleHolds(on: boolean): Promise<void>;
      /** Chooses the app menu's item of this id as a click on it would (Help's
       * `help-debug-report`), on any platform, the menu bar being the Mac's alone; false when the
       * menu has no such item. With `answers`, the item's native dialogs are answered so
       * (main/debug-report.ts `scriptedAnswers`), and it resolves with what came of it in words. */
      menuItem(id: string, answers?: unknown): Promise<boolean | string>;
    };
  }
}

type Verify = NonNullable<AtlasBridge["verify"]>;
const on = sync<boolean>("atlas:verify-run");
const say = invoke<Verify["say"]>("atlas:verify-say", 2);
const capsuleShow = invoke<Verify["capsuleShow"]>("atlas:verify-capsule-show", 1);
const capsuleState = invoke<Verify["capsuleState"]>("atlas:verify-capsule-state");
const capsulePressing = invoke<Verify["capsulePressing"]>("atlas:verify-capsule-pressing", 1);
const capsuleHolds = invoke<Verify["capsuleHolds"]>("atlas:verify-capsule-holds", 1);
const menuItem = invoke<Verify["menuItem"]>("atlas:verify-menu-item", 2);

export const verifyEdge = edge(
  "verify",
  custom((pipe): Verify | undefined =>
    pipe.sendSync(on) === true
      ? {
          say: (words, expectedApp) => pipe.invoke(say, words, expectedApp),
          capsuleShow: (view) => pipe.invoke(capsuleShow, view),
          capsuleState: () => pipe.invoke(capsuleState),
          capsulePressing: (down) => pipe.invoke(capsulePressing, down),
          capsuleHolds: (holds) => pipe.invoke(capsuleHolds, holds),
          menuItem: (id, answers) => pipe.invoke(menuItem, id, answers),
        }
      : undefined,
  ),
  { on, say, capsuleShow, capsuleState, capsulePressing, capsuleHolds, menuItem },
);
