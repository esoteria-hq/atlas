// A picture printed in dots, ruled at the Seam's angle: how dark it is at a
// point says how big the dot there is, on a screen ruled along the Seam. Plain arithmetic, so a
// picture is a few short paths of round-ended strokes that take their ink from the words around
// them.

/** How dark a picture is at a point, 0 for bare paper to 1 for solid ink. */
type Tone = (x: number, y: number) => number;

/** The dots of one size: `d` is a point per dot, drawn by a round-ended stroke `width` wide. */
export interface Dots {
  readonly width: number;
  readonly d: string;
}

/** The Seam's own angle, a rise of 2 for a run of 1. */
const RISE = 2 / Math.sqrt(5);
const RUN = 1 / Math.sqrt(5);
const SIZES = 9;

const short = (n: number) => String(Math.round(n * 10) / 10);

/** `tone` over a `w` by `h` picture, on a screen of `pitch` px. */
export function halftone(w: number, h: number, pitch: number, tone: Tone): Dots[] {
  const sizes = Array.from({ length: SIZES }, () => "");
  const reach = Math.ceil(Math.hypot(w, h) / pitch);
  for (let i = -reach; i <= reach; i += 1)
    for (let j = -reach; j <= reach; j += 1) {
      const x = (i * RUN + j * RISE) * pitch;
      const y = (j * RUN - i * RISE) * pitch;
      if (x < 0 || y < 0 || x > w || y > h) continue;
      const size = Math.round(Math.sqrt(Math.min(1, Math.max(0, tone(x, y)))) * SIZES);
      if (size > 0) sizes[size - 1] += `M${short(x)} ${short(y)}h0`;
    }
  return sizes.flatMap((d, i) =>
    d ? [{ width: Math.round(((i + 1) / SIZES) * pitch * 106) / 100, d }] : [],
  );
}
