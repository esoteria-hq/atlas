// The moments Atlas teaches once, kept on this computer; the one owner of their stored keys.
import { holdKept, keep, readKept } from "./kept";

const KEY_TAUGHT = "atlas.taught.compose-key";
const UNBLOCK_TAUGHT = "atlas.taught.working-again";

/** Whether the Compose key's keycaps have pulsed on this computer; marks it so as it answers. */
export function teachKeyOnce(): boolean {
  if (readKept(KEY_TAUGHT, "1") !== null) return false;
  keep(KEY_TAUGHT, "1");
  return true;
}

/** Whether this is the first "Atlas is working again." here; marks it so as it answers. */
export function firstUnblock(): boolean {
  if (readKept(UNBLOCK_TAUGHT, "1") !== null) return false;
  keep(UNBLOCK_TAUGHT, "1");
  return true;
}

/** Holds what this owner keeps across Sign out's emptying of the storage (store/sign-out.ts). */
export const holdTaught = () => holdKept([KEY_TAUGHT, UNBLOCK_TAUGHT]);
