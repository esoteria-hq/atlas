// The Atlas mark and the small-size lockup: drawings from the brand kit, never type.
import lockupSmallLit from "../assets/brand/lockup-small-lit-light.svg";
import lockupSmall from "../assets/brand/lockup-small-light.svg";
import markSmallLit from "../assets/brand/mark-small-lit-light.svg";
import markSmall from "../assets/brand/mark-small-light.svg";

/** Drawn this tall and over, the lit small cut; under it, the flat one. */
export const LIT_FROM_PX = 40;
const LIT = { lockup: lockupSmallLit, mark: markSmallLit };

/** The Atlas mark at `size` px. */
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

/** The app's one lockup size: 40 px tall, where "by esoteria" reads at the app's 12 px text. */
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
