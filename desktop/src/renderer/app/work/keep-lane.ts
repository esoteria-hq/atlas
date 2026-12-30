// A lane come back to stands where it was left: how far along it was is noted as it goes, and given
// back once what stands on it is drawn again (components/walk.tsx).
import { after, type Cancel, nextFrame } from "../../lib/timers";
import { $comingBackTo } from "../shell/keep-place";

const left = new Map<string, number>();
/** How long the lane's own things may take to draw. */
const DRAWS_MS = 1_500;
const OWN_MOVES = ["wheel", "pointerdown", "keydown"] as const;

/** For a ref on something inside the lane: notes and gives back its place under `name`. */
export function keepLane(node: HTMLElement | null, name: string): Cancel | undefined {
  const lane = node?.closest<HTMLElement>("[data-walk-lane]");
  if (!lane) return undefined;
  const to = $comingBackTo.get() === null ? 0 : (left.get(name) ?? 0);
  let frame: Cancel = () => undefined;
  let giving = to > 0;
  const stop = () => {
    giving = false;
    frame();
    for (const kind of OWN_MOVES) window.removeEventListener(kind, stop, true);
  };
  const give = () => {
    if (!giving) return;
    if (Math.abs(lane.scrollLeft - to) > 1) lane.scrollLeft = to;
    frame = nextFrame(give);
  };
  const late = giving ? after(DRAWS_MS, stop) : () => undefined;
  if (giving) {
    for (const kind of OWN_MOVES) window.addEventListener(kind, stop, true);
    give();
  }
  const note = () => {
    if (!giving) left.set(name, lane.scrollLeft);
  };
  lane.addEventListener("scroll", note, { passive: true });
  return () => {
    stop();
    late();
    lane.removeEventListener("scroll", note);
  };
}
