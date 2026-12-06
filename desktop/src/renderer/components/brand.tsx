// The Atlas logo is always the dark tile with its light, on a light background as on a dark one.
// Both files are made by scripts/make_app_icon.py from esoteria.ai's own logo files; the wordmark
// beside the tile is the brand kit's drawing, never type.
import lockup from "../assets/brand/lockup-small-light.svg";
import mark from "../assets/brand/mark-small-light.svg";

/** The Atlas mark, the tile alone, at `size` px. (The name stays Knot so every caller keeps
 * working.) */
export function Knot({ size = 22 }: { size?: number; crop?: boolean }) {
  return (
    <img
      src={mark}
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

/** The app's one lockup size (V-R10): `Lockup size={21}` is 40 px tall. The open rail and every
 * takeover header draw it. */
export const APP_LOCKUP = 21;

/** The tile and "Atlas"; `size` is the wordmark's cap size. */
export function Lockup({ size = 18 }: { size?: number }) {
  return (
    <img
      src={lockup}
      data-brand="lockup"
      alt="Atlas"
      style={{ height: Math.round(size * 1.9), width: "auto" }}
      className="block flex-none"
      draggable={false}
    />
  );
}
