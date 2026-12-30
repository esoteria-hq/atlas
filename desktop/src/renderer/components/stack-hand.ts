// A stack on Home: leaves of one kind stand one behind the other, the first whole and the
// next two showing an edge over it. Pressed over that edge, or by its name, it opens: every leaf
// is a row of its own, all of them read at once and any of them one press away. Escape, a press
// anywhere else or opening one of them puts it back. At rest the keyboard and the clock bring
// what they reach to the front. The leaves keep their order in the page, so what is heard and
// tabbed through is the plain list.
import { $lifted } from "../store/home-day";
import { goTo } from "../lib/go-to";
import { prefersReducedMotion } from "../lib/reduced-motion";
import { turnOrb } from "./orb/orb-hand";
import { inField } from "./open-layer";
import { OPENED } from "./row-hand";

/** How many show an edge behind the first. */
const EDGES = 2;
/** The leaf a stack was left at is in front again for this long. */
const LEFT_MS = 10 * 60_000;
/** An open stack's head and the space round it, and the least its rows are given. */
const HEAD_PX = 44;
const LEAST_FAN_PX = 180;
/** As app/home/stack.css lays the open rows. */
const ROW_GAP_PX = 6;
const ROW_PAD_PX = 8;
const OPENS_MS = 340;
const SHUTS_MS = 240;
const PAPER = "cubic-bezier(0.23, 1, 0.32, 1)";

/** A leaf's own key, and the one that folds rows away. */
const ROW = ".home-leaf-key, [data-fold-row] > button";
/** The key last pressed in any stack, to tell the second press of a pair from one of its own. */
let pressed: Element | null = null;

/** When each open stack was opened and where the hand was then, and how soon and how near a second
 * press still belongs to the first. */
const opened = new WeakMap<HTMLElement, { at: number; x: number; y: number }>();
const PAIR_MS = 500;
const PAIR_PX = 24;
/** A hand that has gone less than this hasn't moved. */
const STILL_PX = 4;
let hand = { x: 0, y: 0 };

/** Which leaf is in front, kept while a stack is taken hold of anew. */
const fronts = new WeakMap<HTMLElement, number>();
/** The leaf each stack was left at, by the stack's name: come back to, it stands as it was. */
const left = new Map<string, { key: string; at: number }>();
/** Where each leaf stood as its stack was asked to open or shut, to go from. */
const stood = new WeakMap<HTMLElement, Map<HTMLElement, DOMRect>>();

const leavesOf = (group: HTMLElement): HTMLElement[] =>
  [...(group.querySelector(":scope > .home-leaves")?.children ?? [])].filter(
    (one): one is HTMLElement => one instanceof HTMLElement,
  );

/** Notes where everything stands, just before a stack opens or shuts. */
export function noteStack(group: HTMLElement | null): void {
  if (!group) return;
  // Open, it keeps its place in the row.
  if (group.dataset.fan === undefined)
    group.style.setProperty("--stack-wide", `${group.offsetWidth}px`);
  stood.set(group, new Map(leavesOf(group).map((leaf) => [leaf, leaf.getBoundingClientRect()])));
}

/** Each leaf goes from where it stood to where it is now, the first leading. */
function goFrom(group: HTMLElement, open: boolean): void {
  const from = stood.get(group);
  stood.delete(group);
  if (!from || prefersReducedMotion()) return;
  leavesOf(group).forEach((leaf, at) => {
    const was = from.get(leaf);
    const now = leaf.getBoundingClientRect();
    if (!was || !now.width || typeof leaf.animate !== "function") return;
    const [dx, dy] = [was.left - now.left, was.top - now.top];
    const seen = leaf.dataset.behind === "0";
    leaf.animate(
      [
        {
          transform: `translate(${dx}px, ${dy}px) scale(${was.width / now.width})`,
          opacity: seen || !open ? 1 : 0.2,
        },
        {
          transform: open || seen ? "none" : getComputedStyle(leaf).transform,
          opacity: open || seen ? 1 : 0.6,
        },
      ],
      {
        duration: open ? OPENS_MS : SHUTS_MS,
        delay: open ? Math.min(at, 6) * 16 : 0,
        easing: PAPER,
        fill: "backwards",
      },
    );
  });
}

/** Takes hold of the stack in `node` for as long as it is drawn, `open` or not. */
export function holdStack(
  node: HTMLElement | null,
  open: boolean,
  on: { readonly count: (of: number) => void; readonly shut: () => void },
): (() => void) | undefined {
  if (!node) return undefined;
  let front = fronts.get(node) ?? 0;
  const name = node.dataset.stackName ?? "";
  const was = left.get(name);
  let backTo = !fronts.has(node) && was && Date.now() - was.at < LEFT_MS ? was.key : null;
  /** Says to each leaf how far behind it stands. */
  const stand = () => {
    const all = leavesOf(node);
    front = Math.min(front, Math.max(0, all.length - 1));
    const back = all.findIndex((one) => backTo && one.dataset.listKey === backTo);
    if (back >= 0) {
      front = back;
      backTo = null;
    }
    // What a card is open from is in front, whichever it was.
    const spread = all.findIndex((one) => one.querySelector(OPENED));
    if (spread >= 0) front = spread;
    node.querySelector(":scope > .home-leaves")?.toggleAttribute("data-stack", all.length > 1);
    all.forEach((leaf, at) => {
      const behind = (at - front + all.length) % all.length;
      const said = behind > EDGES ? "under" : String(behind);
      if (leaf.dataset.behind !== said) leaf.dataset.behind = said;
    });
    fronts.set(node, front);
    node.style.setProperty("--fan-tall", `${open ? fanTall(node) : 0}px`);
    on.count(all.length);
    if (open && all.length < 2) on.shut();
  };
  const bring = (to: number) => {
    if (to === front || to < 0) return;
    turnOrb(to > front ? 0.9 : -0.9);
    front = to;
    backTo = null;
    const key = leavesOf(node)[to]?.dataset.listKey;
    if (key) left.set(name, { key, at: Date.now() });
    stand();
  };
  // A second press meant for what stood here before the rows moved is for none of them.
  const again = (event: MouseEvent) => {
    const on = event.target instanceof Element ? event.target.closest("button") : null;
    if (event.detail > 1 && on && on !== pressed) {
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    pressed = on;
    hand = { x: event.clientX, y: event.clientY };
  };
  const leafOf = (target: EventTarget | null) =>
    leavesOf(node).findIndex((one) => target instanceof Node && one.contains(target));
  // One opened from the open stack: the stack shuts behind it, with that one in front.
  const press = (event: MouseEvent) => {
    if (!open || event.defaultPrevented || !(event.target instanceof Element)) return;
    if (!event.target.closest(ROW)) return;
    bring(leafOf(event.target));
    if (!event.target.closest("[data-fold-row]")) on.shut();
  };
  const reached = (event: FocusEvent) => {
    if (!open && document.documentElement.dataset.keyboard !== undefined)
      bring(leafOf(event.target));
  };
  /** What stands over the page, such as a notice with its Undo, is not elsewhere on it. */
  const elsewhere = (target: EventTarget | null) =>
    target instanceof Element && !node.contains(target) && !target.closest(".toast");
  if (!open) opened.delete(node);
  else if (!opened.has(node)) opened.set(node, { at: performance.now(), ...hand });
  const ofAPair = (event: Event) => {
    const was = opened.get(node);
    if (!was || !(event instanceof PointerEvent) || performance.now() - was.at > PAIR_MS)
      return false;
    return Math.hypot(event.clientX - was.x, event.clientY - was.y) < PAIR_PX;
  };
  const outside = (event: Event) => {
    // The second press of a pair may land beside the rows the first one brought up.
    if (!elsewhere(event.target) || ofAPair(event)) return;
    noteStack(node);
    on.shut();
  };
  const walk = (event: KeyboardEvent) => {
    node.removeAttribute("data-still");
    if (inField(event.target)) return;
    const rows = leavesOf(node).map((one) => one.querySelector<HTMLElement>(ROW));
    const at = rows.findIndex((one) => one?.parentElement?.contains(document.activeElement));
    const by = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: rows.length - 1 }[event.key];
    if (by === undefined) return;
    event.preventDefault();
    event.stopPropagation();
    goTo(rows[Math.max(0, Math.min(rows.length - 1, by))]);
  };
  // The keyboard gone on elsewhere shuts it. A press gives the focus away too, and is judged above.
  const gone = (event: FocusEvent) => {
    if (document.documentElement.dataset.keyboard !== undefined) outside(event);
  };
  const key = (event: KeyboardEvent) => {
    if (event.key !== "Escape" || event.defaultPrevented || inField(event.target)) return;
    event.preventDefault();
    noteStack(node);
    on.shut();
    // Where the keyboard was in it, that one is in front as it shuts.
    bring(leafOf(document.activeElement));
  };
  // The clock pulled to a leaf's hour brings it forward, and what was in front comes back with the
  // clock.
  let before: number | null = null;
  const stopLifts = $lifted.listen((lifted) => {
    if (open) return;
    const at = leavesOf(node).findIndex((one) => lifted && one.dataset.listKey === lifted);
    if (at >= 0) {
      before = before ?? front;
      bring(at);
    } else if (before !== null && !lifted) {
      bring(before);
      before = null;
    }
  });
  node.toggleAttribute("data-still", open);
  stand();
  goFrom(node, open);
  // One put back in the open list has the focus its notice took with it.
  let had = leavesOf(node);
  const back = () => {
    const all = leavesOf(node);
    const [fresh, more] = all.filter((one) => !had.includes(one));
    had = all;
    const on = document.activeElement;
    if (open && fresh && !more && (on === document.body || on?.closest(".toast")))
      goTo(fresh.querySelector<HTMLElement>(ROW));
  };
  const changed = new MutationObserver(() => {
    stand();
    back();
  });
  changed.observe(node, { childList: true, subtree: true });
  node.addEventListener("click", again, true);
  node.addEventListener("click", press, true);
  node.addEventListener("focusin", reached);
  const stirred = (event: PointerEvent) => {
    if (Math.hypot(event.clientX - hand.x, event.clientY - hand.y) > STILL_PX)
      node.removeAttribute("data-still");
    // The row cut at the list's foot comes up whole as the hand is on it, keys and all.
    const { target } = event;
    const row = leavesOf(node).find((one) => target instanceof Node && one.contains(target));
    const list = row?.parentElement;
    if (!row || !list) return;
    const cut =
      row.getBoundingClientRect().bottom + ROW_GAP_PX - 1 - list.getBoundingClientRect().bottom;
    if (cut > 1) list.scrollTop += cut;
  };
  // Its place in the row is as wide as the row was: in one of another width it shuts.
  const wide = window.innerWidth;
  const sized = () => {
    if (window.innerWidth === wide) stand();
    else on.shut();
  };
  if (open) {
    node.addEventListener("pointermove", stirred);
    window.addEventListener("pointerdown", outside, true);
    document.addEventListener("focusin", gone);
    node.addEventListener("keydown", walk);
    document.addEventListener("keydown", key);
    window.addEventListener("resize", sized);
  }
  return () => {
    stopLifts();
    changed.disconnect();
    node.removeEventListener("click", again, true);
    node.removeEventListener("click", press, true);
    node.removeEventListener("focusin", reached);
    node.removeEventListener("pointermove", stirred);
    window.removeEventListener("pointerdown", outside, true);
    document.removeEventListener("focusin", gone);
    node.removeEventListener("keydown", walk);
    document.removeEventListener("keydown", key);
    window.removeEventListener("resize", sized);
  };
}

/** With more rows than there is room for, the last one in sight is cut at its middle: a row cut at
 * its edge reads as the end. */
function roomFor(room: number, node: HTMLElement): number {
  const rows = leavesOf(node);
  const row = rows[0]?.offsetHeight ?? 0;
  const pitch = row + ROW_GAP_PX;
  if (!row || rows.length * pitch <= room) return Math.round(room);
  return (
    ROW_PAD_PX + Math.floor((room - ROW_PAD_PX - row / 2) / pitch) * pitch + Math.round(row / 2)
  );
}

/** How tall the open stack is, and which way it has room: its name stands over it. */
function fanTall(node: HTMLElement): number {
  const list = node.querySelector<HTMLElement>(":scope > .home-leaves");
  const page = node.closest<HTMLElement>("[data-home]");
  if (!list || !page) return 0;
  const at = node.getBoundingClientRect();
  const whole = page.getBoundingClientRect();
  node.toggleAttribute("data-fan-left", at.left + list.offsetWidth > whole.right - 12);
  // It rises to the day's line and no further: past that its rows scroll. In a short window the
  // line waits too (app/home/stack.css), so it may rise to the hour.
  const short = window.innerHeight <= 760;
  const over = page.querySelector(short ? "[data-home-head]" : "[data-home-words]");
  const room = over ? at.bottom - over.getBoundingClientRect().bottom - HEAD_PX : 0;
  node.style.setProperty("--fan-room", `${roomFor(Math.max(LEAST_FAN_PX, room), node)}px`);
  // Its own room for shadows is not part of it.
  node.style.setProperty("--fan-wide", `${list.clientWidth - 16}px`);
  return list.offsetHeight - 8;
}
