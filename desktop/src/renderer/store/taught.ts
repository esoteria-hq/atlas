// The moments Atlas teaches once (REDESIGN-R5 14, FIX-SPEC-R5 R30): the first lit card's keycaps
// pulse once, and the first "Atlas is working again." stays 4 s. A per-viewer convenience kept in
// localStorage, the one owner of its keys (stored-values.json). Blocked storage teaches every time,
// which costs one pulse.
import { keep, readKept } from "./kept";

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
