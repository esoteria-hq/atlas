// The Atlas mark (the crescent a, 2026-11-20; was the Gather dots) and the small-size lockup (brand v5, esoteria-brand-assets 01 Logos:
// "Lockup - small sizes", drawn Atlas wordmark, "by esoteria" larger for headers under 48px).
// Both are drawings, not type: the wordmark is never set in a font. Every file here is the kit's
// own (scripts/brand-kit.json), synced by the kit's sync_kit.py.
import lockupSmallLit from "../assets/brand/lockup-small-lit-light.svg";
import lockupSmall from "../assets/brand/lockup-small-light.svg";
import markSmallLit from "../assets/brand/mark-small-lit-light.svg";
import markSmall from "../assets/brand/mark-small-light.svg";

/** S-39 (V-P1): one rule by size. Drawn 40 px tall and over, the lit small cut; under that, the flat
 * small cut. The crescent a (2026-11-20) is one solid drawing at every size and has no lit cut, so the
 * kit's lit files equal its flat ones; the rule stays so a future lit cut needs no code change. */
export const LIT_FROM_PX = 40;
// To undo S-39, name the flat files here: `= { lockup: lockupSmall, mark: markSmall }`.
const LIT = { lockup: lockupSmallLit, mark: markSmallLit };

/** The Atlas mark at `size` px. (The name stays Knot so every caller keeps working.) */
export function Knot({ size = 22 }: { size?: number; crop?: boolean }) {
  return (
    <img
      src={size >= LIT_FROM_PX ? LIT.mark : markSmall}
      data-brand="mark"
      width={size}
      height={size}
      alt=""
      aria-hidden="true"
      className="block flex-none"
      draggable={false}
    />
  );
}

/** The app's one lockup size (V-R10): `Lockup size={21}` is 40 px tall, where "by esoteria" reads
 * at the app's own 12 px text. The open rail and every takeover header draw it. */
export const APP_LOCKUP = 21;

/** `size` is the wordmark's cap size; one image named "Atlas by esoteria" (or "Atlas"). */
export function Lockup({ size = 18, by = true }: { size?: number; by?: boolean }) {
  const height = Math.round(size * 1.9);
  return (
    <img
      src={height >= LIT_FROM_PX ? LIT.lockup : lockupSmall}
      data-brand="lockup"
      alt={by ? "Atlas by esoteria" : "Atlas"}
      style={{ height, width: "auto" }}
      className="block flex-none"
      draggable={false}
    />
  );
}
