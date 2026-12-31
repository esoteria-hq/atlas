// The layer Atlas stands in as the sun: it follows the sun (SunWay.tsx), a frame at a time,
// without the page being drawn again.
import { watchForUser } from "../../store/about";
import { $sun } from "../../store/sun";

/** Room beside the sun for what floats there. */
const BESIDE = { from: 32, edge: 16, most: 460, least: 120 };
/** How far round Atlas's middle nothing of the page's may stand, over a page and over Home. */
const ROUND = { page: 28, home: 42 };
/** Under this the page's own keys need the room beside the sun. */
const NARROW = 900;

/** Holds the layer to the sun for as long as it is drawn. */
export function sunLayer(node: HTMLElement | null): (() => void) | undefined {
  const sheet = node?.parentElement;
  if (!node || !sheet) return undefined;
  const leaves = [followSun(node, sheet), watchForUser()];
  return () => leaves.forEach((leave) => leave());
}

/** The line at the top that says Atlas is out of reach or something is broken, in the sheet's own
 * pixels; null with none. */
function lineIn(sheet: HTMLElement): DOMRect | null {
  const line = sheet.querySelector("[data-bar-line]")?.getBoundingClientRect();
  if (!line?.width) return null;
  const box = sheet.getBoundingClientRect();
  return new DOMRect(line.left - box.left, line.top - box.top, line.width, line.height);
}

/** Left of the line where they would stand on it, or under it where there is no room to its
 * left. */
function clearOf(
  line: DOMRect | null,
  at: { x: number; y: number },
  round: number,
): { x: number; y: number } {
  if (!line) return at;
  const { x, y } = at;
  const on =
    x > line.left - round &&
    x < line.right + round &&
    y > line.top - round &&
    y < line.bottom + round;
  if (!on) return at;
  return line.left - round > 120 && x < line.left + 90
    ? { x: line.left - round, y }
    : { x, y: line.bottom + round };
}

function followSun(node: HTMLElement, sheet: HTMLElement): () => void {
  const follow = () => {
    const width = sheet.clientWidth;
    const { x, y, near, night, low } = $sun.get() ?? {
      x: width * 0.55,
      y: 38,
      near: 0,
      night: 0,
      low: 0,
    };
    const line = lineIn(sheet);
    const at = clearOf(
      line,
      {
        x,
        y: y - Math.min(sheet.querySelector("main")?.scrollTop ?? 0, 224) * (1 - near),
      },
      near > 0.5 ? ROUND.home : ROUND.page,
    );
    node.style.transform = `translate3d(${at.x}px, ${at.y}px, 0)`;
    node.style.setProperty("--near", near.toFixed(3));
    node.style.setProperty("--night", night.toFixed(3));
    node.style.setProperty("--low", low.toFixed(3));
    const right = width - x - BESIDE.from - BESIDE.edge;
    const left = x - BESIDE.from - BESIDE.edge;
    const side = right >= 200 || right >= left ? "right" : "left";
    const room = Math.min(BESIDE.most, side === "right" ? right : left);
    node.dataset.side = side;
    // A line saying something is wrong has the room beside them to itself.
    node.toggleAttribute("data-tight", !!line || room < BESIDE.least || width < NARROW);
    node.toggleAttribute("data-home-sun", near > 0.5);
    node.style.setProperty("--room", `${Math.max(0, Math.round(room))}px`);
  };
  follow();
  const stop = $sun.listen(follow);
  const sized = new ResizeObserver(follow);
  sized.observe(sheet);
  // A page's head goes up as it is scrolled, and they go with it.
  sheet.addEventListener("scroll", follow, { passive: true, capture: true });
  const bar = sheet.querySelector("[data-top-bar]");
  const said = new MutationObserver(follow);
  if (bar) said.observe(bar, { childList: true, subtree: true, characterData: true });
  return () => {
    stop();
    sized.disconnect();
    said.disconnect();
    sheet.removeEventListener("scroll", follow, { capture: true });
  };
}
