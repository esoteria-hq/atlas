// What every voice press lets go of when the user leaves: the screen, the words held and the reply.
import { powerMonitor } from "electron";
import type { CapsuleWindow } from "./capsule";
import type { Compose } from "./compose";
import type { Dictate } from "./dictate";
import type { ScreenControlController } from "./screen-control";

/** Clears every press when the computer sleeps or locks, or the capsule's page goes, and returns
 * the same clearing for signing out and quitting. */
export function clearingVoice(at: {
  screenControl: Pick<ScreenControlController, "abort">;
  dictate: Dictate;
  compose: Compose;
  capsule: CapsuleWindow;
}): () => void {
  const clear = () => {
    at.screenControl.abort("disconnect");
    at.dictate.controller.forget();
    at.compose.controller.cancel();
    at.compose.letGo();
  };
  powerMonitor.on("suspend", clear);
  powerMonitor.on("lock-screen", clear);
  at.capsule.onRendererGone = clear;
  return clear;
}
