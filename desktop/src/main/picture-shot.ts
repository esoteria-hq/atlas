// The picture of a page drawn offscreen, sure to be of the page as it is now, and whole.
//
// Electron hands over the last frame it finished. Under load that is one from before the page's
// heaviest layer was drawn: the sea with no boat on it. And Chromium leaves a square of a page
// heavy with filters out of a frame now and then, another square each time. So every shot wears a
// mark in a corner of its own, which only a frame drawn since can show; the picture is kept once
// two shots agree; and each lends the other the corner its mark covers.
import { type NativeImage, nativeImage, type WebContents } from "electron";

/** The page's pixels each of its own takes in the picture. */
const SCALE = 2;
/** The mark, in the page's own pixels: upright bars, black and white in turn, which come out as
 * themselves whatever this screen does to colours. */
const BARS = 4;
const BAR = 2;
const TALL = 4;
const CORNERS = ["top:0;left:0", "top:0;right:0", "bottom:0;left:0", "bottom:0;right:0"] as const;
/** How long a new frame may take to come. */
const FRESH_MS = 10_000;
const LOOK_EVERY_MS = 40;

interface Shot {
  readonly corner: number;
  readonly image: NativeImage;
  readonly pixels: Buffer;
  readonly width: number;
  readonly height: number;
}

const NAME = "atlas-shot-mark";
const UNMARK = `document.getElementById("${NAME}")?.remove()`;

// Runs in the page: has all of it drawn again, with the mark in this corner.
const marked = (corner: number) => `(async () => {
  const drawn = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const page = document.documentElement;
  const before = page.style.visibility;
  ${UNMARK};
  page.style.visibility = "hidden";
  await drawn();
  const mark = document.createElement("i");
  mark.id = "${NAME}";
  mark.style.cssText = "all:initial;position:fixed;${CORNERS[corner]};width:${BARS * BAR}px;height:${TALL}px;" +
    "z-index:2147483647;pointer-events:none;" +
    "background:repeating-linear-gradient(90deg,#000 0 ${BAR}px,#fff ${BAR}px ${2 * BAR}px)";
  page.append(mark);
  page.style.visibility = before;
  await drawn();
})()`;

/** Where a corner's mark is in the picture. */
function markAt(corner: number, width: number, height: number) {
  const [wide, tall] = [BARS * BAR * SCALE, TALL * SCALE];
  return {
    left: corner % 2 ? width - wide : 0,
    top: corner > 1 ? height - tall : 0,
    wide,
    tall,
  };
}

function wearsMark({ corner, pixels, width, height }: Shot): boolean {
  const { left, top, tall } = markAt(corner, width, height);
  return Array.from({ length: BARS }, (_, bar) => {
    const x = left + (bar + 0.5) * BAR * SCALE;
    const at = ((top + tall / 2) * width + x) * 4;
    const light = ((pixels[at] ?? 0) + (pixels[at + 1] ?? 0) + (pixels[at + 2] ?? 0)) / 3;
    return bar % 2 ? light > 200 : light < 55;
  }).every(Boolean);
}

/** `onto` with the pixels a corner's mark covers taken from `from`, or blacked out. */
function patched(onto: Shot, corner: number, from?: Shot): Shot {
  const pixels = Buffer.from(onto.pixels);
  const { left, top, wide, tall } = markAt(corner, onto.width, onto.height);
  for (let row = top; row < top + tall; row += 1) {
    const at = (row * onto.width + left) * 4;
    if (from) from.pixels.copy(pixels, at, at, at + wide * 4);
    else pixels.fill(0, at, at + wide * 4);
  }
  return { ...onto, pixels };
}

/** Whether two shots show the same but for where either wears its mark. */
function agree(one: Shot, other: Shot): boolean {
  const bare = (shot: Shot) => patched(patched(shot, one.corner), other.corner).pixels;
  return one.width === other.width && one.height === other.height && bare(one).equals(bare(other));
}

/** A shot of the page drawn since this was called; as it last came when that takes too long. */
async function fresh(page: WebContents, corner: number): Promise<Shot> {
  await page.executeJavaScript(marked(corner));
  const until = Date.now() + FRESH_MS;
  for (;;) {
    const image = await page.capturePage();
    const shot = { corner, image, pixels: image.toBitmap(), ...image.getSize() };
    if (wearsMark(shot) || Date.now() > until) return shot;
    await new Promise((resolve) => setTimeout(resolve, LOOK_EVERY_MS));
  }
}

/** The page's picture. A page that moves never comes out the same twice: its last shot is taken. */
export async function shotOf(page: WebContents): Promise<NativeImage> {
  const shots: Shot[] = [];
  let kept: [Shot, Shot] | null = null;
  for (let corner = 0; corner < CORNERS.length && !kept; corner += 1) {
    const shot = await fresh(page, corner);
    const twin = shots.find((one) => agree(one, shot));
    if (twin) kept = [shot, twin];
    shots.push(shot);
  }
  await page.executeJavaScript(UNMARK);
  const [shot, other] = kept ?? [shots[shots.length - 1], shots[shots.length - 2]];
  if (!shot || !other) throw new Error("no picture of the page came");
  const { pixels, width, height } = patched(shot, shot.corner, other);
  return nativeImage.createFromBitmap(pixels, { width, height });
}
