// The hand of Needs you's tray: where each thing stands on the lane, and how it moves there. What
// opens grows from under the press and the rest slide to their places; a card picked up goes with
// the pointer and, let go far enough, is decided by its own key: up for its yes, down for Not now.
import { prefersReducedMotion } from "../../lib/reduced-motion";
import { after, type Cancel, nextFrame } from "../../lib/timers";
import { inField } from "../../components/open-layer";
import { atRest, overlaid } from "../../components/use-roving-list";
import { $heard, type Heard } from "../../store/voice";
import { type Box, CELL, cellOf, copyOf, laidCells, neighbour, same } from "./tray-cells";
import { arrange, tracksOf } from "./tray-rows";
import { Held, noClick } from "./tray-held";
import { EASE, MOVE_MS, enter, resize } from "./tray-play";

/** What moved the open card: a press on its tile, an arrow, "Show me the next one", its closing,
 * or, with none, a thing that came or went. */
type Moved = "press" | "step" | "next" | "close" | null;

/** Where an arrow that asks for the next thing was pressed: at rest, or on the open card. */
export type StepBy = "rest" | "card";

interface Does {
  /** Opens this thing: one just taken back. */
  open(key: string): void;
  /** Opens the one after the open thing in the queue, and after the last the first again. */
  next(): void;
  /** Something was said yes to, or answered, and can be taken back for a while. `typed`: by a
   * letter, which may be a sentence's first. */
  heard(heard: Heard, typed: boolean): void;
  /** Opens the next thing or the one before it. */
  step(by: 1 | -1, how: StepBy): void;
  /** A flick pressed this thing's yes: a send waits out its Undo off the tray. */
  sent(key: string): void;
}

/** The tray on the page now, for what leaves it. */
const standing = new Set<Tray>();

/** Where a thing on the tray stood on screen before the change under way: by then the page may have
 * moved what is left of it. */
export function stoodAt(key: string): DOMRect | null {
  for (const tray of standing) {
    const box = tray.stoodAt(key);
    if (box) return box;
  }
  return null;
}

/** "Show me the next one", said or pressed. */
export const showNext = (): void => {
  for (const tray of standing) tray.next();
};

/** What was taken back opens again, where the tray still stands. */
export const openAgain = (key: string): void => {
  for (const tray of standing) tray.reopen(key);
};

const GLIDE_MS = 180;
/** An open card stands no taller than this, and reads on inside itself. */
const TALLEST_PX = 600;
/** What a card shows as it opens is mostly read by then. */
const SETTLES_MS = 600;
/** The least a tile can be and still say what it is. */
const LEAST_PX = 64;
/** The pointer has to go this far before a press is a drag. */
const SLOP_PX = 6;
/** For this long after one card takes another's place a press on it does nothing: it was meant for
 * the one before. */
const SWAP_MS = 400;
/** Keys that come up under a still pointer are not to be pressed until they have been seen. */
const KEYS_HELD_MS = 300;

const HOLDS =
  "input, textarea, select, a, [contenteditable='true'], [role='textbox'], .select-text, button:not([data-need-row])";

export class Tray {
  private lane: HTMLElement | null = null;
  private last = new Map<string, Box>();
  private open: string | null = null;
  private stood: string | null = null;
  private wide = 1;
  private scroll = 0;
  private moved: Moved = null;
  private sliding: Cancel | null = null;
  private over: string | null = null;
  private handOn: HTMLElement | null = null;
  private at = { x: 0, y: 0 };
  /** The row each thing keeps for as long as it stands here. */
  private rows = new Map<string, number>();
  /** How a tile or a card looked as it was pressed, to fade while it changes size. */
  private looked = new Map<string, HTMLElement>();
  private swapped = 0;
  /** How tall the open card's words are, and what it leaves of the last row it reaches into. */
  private needs = 0;
  private left = 0;
  private took = "";
  private openedAt = 0;
  /** What the keyboard was last on, here. */
  private held: Element | null = null;
  private heldKey: string | null = null;
  /** Where that stood, once it went. */
  private leftAt: Box | null = null;
  /** A letter is being heard now. */
  private typing = false;
  private does: Does = {
    open: () => undefined,
    next: () => undefined,
    heard: () => undefined,
    step: () => undefined,
    sent: () => undefined,
  };

  readonly next = () => this.does.next();
  readonly reopen = (key: string) => this.does.open(key);

  readonly hears = (does: Does) => {
    this.does = does;
  };

  /** The tray's element: listens while it stands. */
  readonly stand = (root: HTMLElement | null) => {
    const lane = root?.closest<HTMLElement>("[data-walk-lane]");
    if (!root || !lane) return;
    this.lane = lane;
    standing.add(this);
    const scrolled = () => {
      this.scroll = lane.scrollLeft;
    };
    const down = (event: PointerEvent) => this.take(event);
    const pointed = (event: Event) => this.point(cellOf(event.target)?.dataset.needCell ?? null);
    const left = () => {
      this.point(null);
      this.hand(null);
    };
    const moved = (event: PointerEvent) => {
      const went = event.clientX !== this.at.x || event.clientY !== this.at.y;
      this.at = { x: event.clientX, y: event.clientY };
      // Only a hand that moves brings a tile's keys: a tile that slides under it doesn't.
      if (went && event.pointerType !== "touch") this.hand(cellOf(event.target));
    };
    const focused = (event: FocusEvent) => {
      this.held = event.target instanceof Element ? event.target : null;
      this.heldKey = cellOf(event.target)?.dataset.needCell ?? null;
      const cell = cellOf(event.target);
      if (cell && document.documentElement.dataset.keyboard !== undefined) this.bring(cell);
    };
    const stop = () => this.rest();
    const noDrag = (event: Event) => event.preventDefault();
    // A card being read to its end stays put: only a card with nothing to scroll lets the wheel by.
    const read = (event: WheelEvent) => {
      if (Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return;
      const page = event.target instanceof Element ? event.target.closest(".card-frame") : null;
      if (page && page.scrollHeight > page.clientHeight + 1) event.stopPropagation();
    };
    const early = (event: Event) =>
      event.isTrusted &&
      performance.now() - this.swapped < SWAP_MS &&
      event.target instanceof Element &&
      event.target.closest("[data-need]") !== null;
    const pressed = (event: Event) => {
      if (early(event)) {
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      says(event.target);
      const next = cellOf(event.target)?.nextElementSibling;
      if (next instanceof HTMLElement) this.look(next.dataset.needCell);
    };
    const keyed = (event: KeyboardEvent) => {
      // An answer's letter, as much as Return, was meant for the card before.
      const letter = event.key.length === 1 && !event.metaKey && !event.ctrlKey && !event.altKey;
      if (letter) {
        this.typing = true;
        after(0, () => {
          this.typing = false;
        });
      }
      if ((event.key === "Enter" || letter) && early(event)) {
        event.preventDefault();
        event.stopPropagation();
      } else this.key(event);
    };
    // Before the lane's own arrows, which would only slide it.
    window.addEventListener("keydown", keyed, true);
    lane.addEventListener("scroll", scrolled, { passive: true });
    lane.addEventListener("wheel", stop, { passive: true });
    root.addEventListener("pointerdown", down);
    root.addEventListener("pointerover", pointed);
    root.addEventListener("pointermove", moved);
    root.addEventListener("pointerleave", left);
    lane.addEventListener("pointerleave", left);
    root.addEventListener("focusin", focused);
    root.addEventListener("dragstart", noDrag);
    root.addEventListener("wheel", read, { passive: true });
    root.addEventListener("click", pressed, true);
    const sized =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(() => {
            arrange(this.lane, this.rows, this.left);
            this.seated(() => this.fit(true));
            this.last = this.measure();
            this.mark();
          });
    sized?.observe(lane);
    // The rule draws its marks again whenever the lane changes, so what they show is put back.
    const rule = lane.closest("[data-walk]");
    const drawn = new MutationObserver((changes) => {
      if (changes.some((one) => !lane.contains(one.target))) this.mark();
    });
    if (rule) drawn.observe(rule, { childList: true, subtree: true });
    let soon: Cancel | null = null;
    const changed = () => {
      soon ??= nextFrame(() => {
        soon = null;
        this.refit();
      });
    };
    const inOpen = (at: Node) =>
      !!(at instanceof Element ? at : at.parentElement)?.closest("[data-need]");
    const said = new MutationObserver((changes) => {
      if (changes.some((one) => inOpen(one.target))) changed();
    });
    said.observe(root, { childList: true, characterData: true, subtree: true });
    root.addEventListener("input", changed);
    // As it is heard, before the card is drawn counting it down.
    const hearing = $heard.listen((now, was) => {
      for (const [target, heard] of Object.entries(now))
        if (was?.[target] !== heard) this.does.heard(heard, this.typing);
    });
    return () => {
      hearing();
      this.rest();
      window.removeEventListener("keydown", keyed, true);
      lane.removeEventListener("scroll", scrolled);
      lane.removeEventListener("wheel", stop);
      root.removeEventListener("pointerdown", down);
      root.removeEventListener("pointerover", pointed);
      root.removeEventListener("pointermove", moved);
      root.removeEventListener("pointerleave", left);
      lane.removeEventListener("pointerleave", left);
      root.removeEventListener("focusin", focused);
      root.removeEventListener("dragstart", noDrag);
      root.removeEventListener("wheel", read);
      root.removeEventListener("click", pressed, true);
      sized?.disconnect();
      drawn.disconnect();
      said.disconnect();
      soon?.();
      root.removeEventListener("input", changed);
      this.lane = null;
      standing.delete(this);
      this.last = new Map();
      this.open = null;
      this.stood = null;
      this.scroll = 0;
      this.rows = new Map();
      this.looked = new Map();
      this.held = null;
    };
  };

  readonly stoodAt = (key: string): DOMRect | null => {
    const box = this.last.get(key);
    const view = this.lane?.getBoundingClientRect();
    if (!box?.w || !view) return null;
    return new DOMRect(view.left + box.x - this.scroll, view.top + box.y, box.w, box.h);
  };

  /** Says how the next open card came to open, before it does, and which that is. */
  readonly opens = (how: Moved, key?: string) => {
    this.moved = how;
    if (how === "step") return;
    this.look(this.open ?? undefined);
    this.look(key);
  };

  private look(key: string | undefined) {
    const cell =
      key && this.lane?.querySelector<HTMLElement>(`[data-need-cell="${CSS.escape(key)}"]`);
    const words =
      cell && cell.querySelector<HTMLElement>(":scope > .need-open, :scope > .need-tile");
    if (!key || !words) return;
    const copy = copyOf(words);
    copy.classList.add("need-was");
    copy.inert = true;
    copy.setAttribute("aria-hidden", "true");
    this.looked.set(key, copy);
  }

  /** Called after each draw: when what is listed or open changed, puts the lane where the eye was
   * and slides what moved. True when what the keyboard was on went with it. */
  readonly settle = (open: string | null, listed: string): boolean => {
    const { lane } = this;
    const drawn = `${open ?? ""}\n${listed}`;
    if (!lane || drawn === this.stood) return false;
    this.stood = drawn;
    // A place that has its Undo to show is no longer the empty one a flick left.
    for (const place of lane.querySelectorAll<HTMLElement>(`${CELL}[data-away]:has(> .need-waits)`))
      delete place.dataset.away;
    this.fit(open !== this.open);
    arrange(this.lane, this.rows, this.left);
    const was = this.last;
    const now = this.measure();
    const before = { open: this.open, scroll: this.scroll, how: this.moved };
    this.last = now;
    this.open = open;
    this.moved = null;
    if (was.size === 0) {
      const box = open ? now.get(open) : undefined;
      if (box) this.place(this.fitted(box, box.x - lane.scrollLeft));
      this.mark();
      return false;
    }
    if (before.how === null && before.open !== null && open !== before.open)
      this.swapped = performance.now();
    if (!same(was, now)) {
      this.hand(null);
      this.place(this.anchor(was, now, before));
      const still = before.how === "step" || prefersReducedMotion() || !("animate" in lane);
      if (!still) this.slide(was, now, before);
    }
    this.looked.clear();
    this.mark();
    const lost = this.held !== null && !this.held.isConnected && atRest();
    if (lost) {
      this.held = null;
      this.leftAt = was.get(this.heldKey ?? "") ?? null;
    }
    return lost;
  };

  /** Gives the open card the rows its words need: one, with tiles going on under it, or more. While
   * it stays open it only ever grows. True when that changed. */
  private fit(anew: boolean): boolean {
    const cell =
      this.lane?.querySelector<HTMLElement>("[data-need-cell][data-leads]") ??
      this.lane?.querySelector<HTMLElement>("[data-need-cell][data-open]");
    const grid = cell?.closest<HTMLElement>(".need-rows");
    if (!cell || !grid) return false;
    const stood = cell.style.getPropertyValue("--row");
    // Out of the way while the rows are measured: an old place may reach past the last of them.
    cell.style.setProperty("--row", "1");
    cell.style.setProperty("--span", "1");
    const rows = tracksOf(grid);
    const [row] = rows;
    if (row === undefined) return false;
    const gap = Number.parseFloat(getComputedStyle(grid).rowGap) || 0;
    const tall = (n: number) => n * row + (n - 1) * gap;
    const words = cell.querySelector(".card-frame");
    const read = words?.scrollTop ?? 0;
    cell.dataset.measured = "";
    const needs = cell.offsetHeight;
    delete cell.dataset.measured;
    let most = 1;
    while (most < rows.length && tall(most + 1) <= TALLEST_PX) most += 1;
    if (anew) this.openedAt = performance.now();
    // Until it has read what it shows it takes any height; from then on it only grows.
    const settling = performance.now() - this.openedAt < SETTLES_MS;
    this.needs = settling ? needs : Math.max(this.needs, needs);
    let span = 1;
    while (span < most && tall(span) < this.needs) span += 1;
    // Where a tile still fits beside it in its last row, it takes only what it needs of that row.
    const left = tall(span) - this.needs - gap;
    const spills = span > 1 && left >= LEAST_PX;
    if (spills) span -= 1;
    const now = `${span}${spills ? ` ${left}` : ""}`;
    this.left = spills ? left : 0;
    cell.style.setProperty("--span", String(span));
    cell.style.setProperty("--row", stood || "1");
    cell.style.setProperty("--tall", `${this.needs}px`);
    cell.toggleAttribute("data-spills", spills);
    if (words && read) words.scrollTop = read;
    const changed = now !== this.took;
    this.took = now;
    return changed;
  }

  /** What the open card says changed while it stood open. */
  private refit() {
    // A key pressed on the card went as it was pressed (Undo): the keyboard stays on the card.
    const card = this.lane?.querySelector<HTMLElement>("[data-need] [data-roving]");
    if (card && this.held && !this.held.isConnected && atRest())
      card.focus({ preventScroll: true });
    const was = this.last;
    const grew = this.seated(() => this.fit(false));
    this.last = this.measure();
    if (!grew) return;
    const { scroll } = this;
    // More rows can put the card further along: the lane goes with it, so it stays where it is.
    const from = was.get(this.open ?? "");
    const to = this.last.get(this.open ?? "");
    if (from && to) this.place(to.x - (from.x - scroll));
    if (!prefersReducedMotion() && this.lane && "animate" in this.lane)
      this.slide(was, this.last, { open: this.open, scroll });
    this.mark();
  }

  /** Lays things out again with the lane left where it was: it is short for a moment while the open
   * card is measured, and the browser would pull it back. */
  private seated(fit: () => boolean): boolean {
    const { lane } = this;
    const at = lane?.scrollLeft ?? 0;
    const changed = fit();
    arrange(this.lane, this.rows, this.left);
    if (lane && lane.scrollLeft !== at) lane.scrollLeft = at;
    this.scroll = lane?.scrollLeft ?? 0;
    return changed;
  }

  /** Where the lane stands after a change, so nothing jumps under the eye. */
  private anchor(
    was: ReadonlyMap<string, Box>,
    now: ReadonlyMap<string, Box>,
    before: { open: string | null; scroll: number; how: Moved },
  ): number {
    const { open } = this;
    const width = this.lane?.clientWidth ?? 0;
    const inView = (box: Box | undefined) =>
      !!box && box.x + box.w > before.scroll && box.x < before.scroll + width;
    const opened = open !== null && open !== before.open ? now.get(open) : undefined;
    const slot = before.open === null ? undefined : was.get(before.open);
    if (opened && open !== null && before.how !== "close") {
      const own = was.get(open);
      // Pressed, it opens where it was pressed; else it takes the open card's place, and the
      // keys stay where they were.
      const at = before.how === "press" || !slot ? own : slot;
      // Only a card that went while the user looks elsewhere leaves the lane where it is.
      const listed = before.open !== null && now.has(before.open);
      if (at && (before.how !== null || listed || !slot || inView(slot)))
        return this.fitted(opened, at.x - before.scroll);
    }
    const kept = [...now].find(([key]) =>
      before.how === "close" ? key === before.open : inView(was.get(key)),
    );
    const at = kept && was.get(kept[0]);
    return kept && at ? kept[1].x - (at.x - before.scroll) : before.scroll;
  }

  /** The lane's place with `box` whole in view, as near `left` from its edge as that allows. */
  private fitted(box: Box, left: number): number {
    const width = this.lane?.clientWidth ?? 0;
    const edge = this.gutter();
    return box.x - Math.max(edge, Math.min(left, width - edge - box.w));
  }

  private gutter(): number {
    return this.lane ? Number.parseFloat(getComputedStyle(this.lane).scrollPaddingLeft) || 0 : 0;
  }

  private place(x: number) {
    const { lane } = this;
    if (!lane) return;
    this.rest();
    const to = Math.max(0, Math.min(lane.scrollWidth - lane.clientWidth, Math.round(x)));
    if (Math.abs(lane.scrollLeft - to) > 0.5) lane.scrollLeft = to;
    this.scroll = lane.scrollLeft;
  }

  /** Each thing goes from where it stood to where it stands. Moves add up, so one that starts
   * while another runs never jumps. */
  private slide(
    was: ReadonlyMap<string, Box>,
    now: ReadonlyMap<string, Box>,
    before: { open: string | null; scroll: number },
  ) {
    const { lane, open } = this;
    if (!lane) return;
    const width = lane.clientWidth;
    const near = (x: number, w: number) => x + w > -200 && x < width + 200;
    // A trip longer than what is in view would only blur by: what is there now comes in instead.
    const far = Math.abs(this.scroll - before.scroll) > width * 1.2;
    if (far) {
      for (const cell of lane.querySelectorAll<HTMLElement>(CELL)) {
        const to = now.get(cell.dataset.needCell ?? "");
        if (to && near(to.x - this.scroll, to.w)) enter(cell);
      }
      return;
    }
    for (const cell of lane.querySelectorAll<HTMLElement>(CELL)) {
      const key = cell.dataset.needCell ?? "";
      const to = now.get(key);
      if (!to) continue;
      const from = was.get(key);
      const at = to.x - this.scroll;
      if (!from) {
        if (near(at, to.w)) enter(cell);
        continue;
      }
      const stood = from.x - before.scroll;
      if (!near(at, to.w) && !near(stood, from.w)) continue;
      const dx = stood - at;
      const dy = from.y - to.y;
      if (Math.abs(dx) > 0.5 || Math.abs(dy) > 0.5)
        cell.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }], {
          duration: MOVE_MS,
          easing: EASE,
          composite: "add",
        });
      // A tile that gives the open card room, or gets it back, does so at the pace of the rest.
      if (from.w === to.w && from.h !== to.h && key !== open)
        cell.animate([{ height: `${from.h}px` }, { height: `${to.h}px` }], {
          duration: MOVE_MS,
          easing: EASE,
        });
      if (from.w !== to.w && (key === open || key === before.open))
        resize(cell, from, to, this.looked.get(key));
    }
    for (const group of lane.querySelectorAll<HTMLElement>("[data-walk-stop]")) {
      const head = group.firstElementChild;
      const name = `:${group.dataset.walkStop ?? ""}`;
      const from = was.get(name);
      const to = now.get(name);
      if (!head || !from || !to) continue;
      const edge = this.gutter();
      const w = head.clientWidth;
      const dx = headAt(from, before.scroll, edge, w) - headAt(to, this.scroll, edge, w);
      if (Math.abs(dx) > 0.5)
        head.animate([{ transform: `translateX(${dx}px)` }, { transform: "none" }], {
          duration: MOVE_MS,
          easing: EASE,
          composite: "add",
        });
    }
  }

  /** Every thing's place on the lane, and each group's, by the lane's own measure. */
  private measure(): Map<string, Box> {
    const boxes = new Map<string, Box>();
    const { lane } = this;
    if (lane) this.wide = Math.max(1, lane.scrollWidth);
    // A thing is measured from the lane, or from what the lane itself is measured from.
    const from = (one: HTMLElement) =>
      one.offsetParent === lane
        ? { x: 0, y: 0 }
        : { x: lane?.offsetLeft ?? 0, y: lane?.offsetTop ?? 0 };
    for (const one of lane?.querySelectorAll<HTMLElement>(`${CELL}, [data-walk-stop]`) ?? [])
      boxes.set(one.dataset.needCell ?? `:${one.dataset.walkStop ?? ""}`, {
        x: one.offsetLeft - from(one).x,
        y: one.offsetTop - from(one).y,
        w: one.offsetWidth,
        h: one.offsetHeight,
      });
    return boxes;
  }

  /** Left and right go through the queue from the open card, or from rest, at once. On a tile the
   * arrows go to the thing that side of it. */
  private key(event: KeyboardEvent) {
    const { lane } = this;
    if (!lane || event.defaultPrevented || overlaid()) return;
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    if (!event.key.startsWith("Arrow") || event.shiftKey) return;
    const at = document.activeElement;
    const cell = cellOf(at);
    const by = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1 : -1;
    const along = event.key === "ArrowRight" || event.key === "ArrowLeft";
    if (!cell) {
      if (!along || (!atRest() && at !== lane) || !this.last.size) return;
      event.preventDefault();
      return this.does.step(by, "rest");
    }
    if (!at?.matches("[data-roving]")) return;
    const onCard = cell.querySelector("[data-need]") !== null;
    if (onCard && along) {
      event.preventDefault();
      return this.does.step(by, "card");
    }
    const cells = laidCells(lane);
    const to = onCard ? cells[cells.indexOf(cell) + by] : neighbour(cell, event.key);
    const stop = to?.querySelector<HTMLElement>("[data-roving]");
    event.preventDefault();
    if (!to || !stop) return;
    stop.focus({ preventScroll: true });
    this.bring(to);
  }

  /** The keyboard's place went with what it was on: with no card open it goes to what stands
   * nearest now. */
  readonly land = () => {
    const cells = [...(this.lane?.querySelectorAll<HTMLElement>(CELL) ?? [])];
    // The thing itself, where it still stands.
    const same = cells.find((cell) => cell.dataset.needCell === this.heldKey);
    const at = this.leftAt;
    const off = (cell: HTMLElement) => {
      const box = this.last.get(cell.dataset.needCell ?? "");
      return box && at ? Math.hypot(box.x - at.x, box.y - at.y) : Number.POSITIVE_INFINITY;
    };
    const near =
      same ??
      cells.reduce<HTMLElement | undefined>(
        (best, cell) => (!best || off(cell) < off(best) ? cell : best),
        undefined,
      );
    near?.querySelector<HTMLElement>("button")?.focus({ preventScroll: true });
  };

  /** The least move that shows a thing whole. */
  private bring(cell: HTMLElement) {
    const { lane } = this;
    if (!lane) return;
    // Where it comes to rest, not where a move under way has it.
    const box = this.last.get(cell.dataset.needCell ?? "");
    if (!box?.w) return;
    const to = this.fitted(box, box.x - lane.scrollLeft);
    if (Math.abs(to - lane.scrollLeft) > 1) this.slideTo(to);
  }

  private slideTo(to: number) {
    const { lane } = this;
    if (!lane) return;
    this.rest();
    if (prefersReducedMotion()) return this.place(to);
    const from = lane.scrollLeft;
    const start = performance.now();
    const step = () => {
      const t = Math.min(1, (performance.now() - start) / GLIDE_MS);
      lane.scrollLeft = from + (to - from) * (1 - (1 - t) ** 3);
      this.sliding = t < 1 ? nextFrame(step) : null;
    };
    this.sliding = nextFrame(step);
  }

  /** Stops what moves the lane by itself: this tray's glide, and the lane's own, which a wheel
   * that goes nowhere ends. */
  private rest() {
    this.sliding?.();
    this.sliding = null;
    const { lane } = this;
    if (lane?.dataset.gliding === undefined) return;
    delete lane.dataset.gliding;
    lane.dispatchEvent(new WheelEvent("wheel", { deltaX: 0, deltaY: 0 }));
  }

  /** Shows a tile's keys to the hand on it, though never where the hand already is: a press there
   * was meant for the tile. */
  private hand(cell: HTMLElement | null) {
    if (cell !== this.handOn) {
      if (this.handOn) delete this.handOn.dataset.hand;
      this.handOn = null;
    }
    const keys = cell?.querySelector<HTMLElement>(":scope > .need-keys");
    if (!cell || !keys || this.handOn === cell) return;
    // Lying down, a tile's keys stand where its last line does.
    const line = cell.querySelector(".need-line")?.getBoundingClientRect();
    const top = cell.getBoundingClientRect().top;
    if (line) keys.style.setProperty("--line", `${line.top + line.height / 2 - top}px`);
    const box = keys.getBoundingClientRect();
    const { x, y } = this.at;
    // Come up under the pointer, they take no press for a moment: that one is still the tile's.
    if (x > box.left - 8 && x < box.right + 8 && y > box.top - 8 && y < box.bottom + 8) {
      keys.dataset.held = "";
      after(KEYS_HELD_MS, () => delete keys.dataset.held);
    }
    cell.dataset.hand = "";
    this.handOn = cell;
  }

  private point(key: string | null) {
    if (key === this.over) return;
    this.over = key;
    this.mark();
  }

  /** On the rule, the open card's mark stands tall and the one under the pointer rises. */
  private mark() {
    const { lane } = this;
    const rule = lane?.parentElement?.querySelector("[data-walk-rule]");
    if (!lane || !rule) return;
    const marks = [...rule.querySelectorAll<HTMLElement>("[data-mark]")];
    const nearest = (key: string | null) => {
      const box = key === null ? undefined : this.last.get(key);
      if (!box) return null;
      const at = (box.x + box.w / 2) / this.wide;
      const off = (mark: HTMLElement) => Math.abs(Number(mark.dataset.mark) - at);
      return marks.reduce<HTMLElement | null>(
        (best, mark) => (!best || off(mark) < off(best) ? mark : best),
        null,
      );
    };
    const open = nearest(this.open);
    const over = nearest(this.over);
    for (const mark of marks) {
      mark.toggleAttribute("data-open", mark === open);
      mark.toggleAttribute("data-over", mark === over);
    }
  }

  /** A press on a thing: still, it is a click; pulled sideways it takes the lane along, pulled up
   * or down it picks the thing up. */
  private take(event: PointerEvent) {
    const { lane } = this;
    const target = event.target instanceof Element ? event.target : null;
    if (!lane || !target || event.button !== 0 || event.pointerType === "touch") return;
    if (event.ctrlKey || event.metaKey || inField(target) || target.closest(HOLDS)) return;
    const cell = cellOf(target);
    // Bare ground is the lane's own to pull.
    if (!cell) return;
    const from = { x: event.clientX, y: event.clientY, scroll: lane.scrollLeft };
    let held: Held | "lane" | null = null;
    let last = { x: event.clientX, y: event.clientY, at: event.timeStamp };
    let speed = { x: 0, y: 0 };
    const move = (next: PointerEvent) => {
      const dx = next.clientX - from.x;
      const dy = next.clientY - from.y;
      const ms = Math.max(1, next.timeStamp - last.at);
      const blend = (old: number, by: number) => old * 0.4 + (by / ms) * 0.6;
      speed = {
        x: blend(speed.x, next.clientX - last.x),
        y: blend(speed.y, next.clientY - last.y),
      };
      last = { x: next.clientX, y: next.clientY, at: next.timeStamp };
      if (!held) {
        if (Math.hypot(dx, dy) < SLOP_PX) return;
        document.documentElement.dataset.trayHeld = "";
        if (Math.abs(dy) > Math.abs(dx)) held = new Held(cell);
        else {
          this.rest();
          held = "lane";
        }
      }
      if (held === "lane") lane.scrollLeft = from.scroll - dx;
      else held.follow(dx, dy);
    };
    const done = (letGo: boolean, at: number) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("keydown", escape, true);
      delete document.documentElement.dataset.trayHeld;
      if (!held) return;
      const quick = at - last.at < 60;
      if (held === "lane") {
        if (letGo && quick) this.coast(-speed.x);
      } else if (held.letGo(letGo, quick ? speed.y : 0) === "yes") this.does.sent(held.key);
      // After its own key, which is pressed by a click.
      noClick();
    };
    const up = (next: PointerEvent) => done(true, next.timeStamp);
    const cancel = () => done(false, 0);
    const escape = (next: KeyboardEvent) => {
      if (next.key !== "Escape" || !held) return;
      next.preventDefault();
      next.stopPropagation();
      done(false, 0);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    window.addEventListener("keydown", escape, true);
  }

  /** The lane goes on as it was thrown, and slows. */
  private coast(speed: number) {
    const { lane } = this;
    if (!lane || prefersReducedMotion() || Math.abs(speed) < 0.1) return;
    let v = speed * 16;
    const step = () => {
      const was = lane.scrollLeft;
      lane.scrollLeft += v;
      v *= 0.94;
      this.sliding = Math.abs(v) < 0.5 || lane.scrollLeft === was ? null : nextFrame(step);
    };
    step();
  }
}

/** A thing put off or turned down goes down as it leaves; one said yes to goes up. */
function says(target: EventTarget | null) {
  const key = target instanceof Element ? target.closest("button") : null;
  const cell = key && cellOf(key);
  if (!key || !cell || key.matches("[data-need-row]")) return;
  const no = /^(Not now|Discard|Deny|Dismiss|Stop|Cancel)/.test(key.textContent?.trim() ?? "");
  cell.dataset.goes = no ? "down" : "up";
}

/** Where a group's name shows: at its start, or held at the lane's edge while any of it is. */
const headAt = (group: Box, scroll: number, edge: number, w: number) =>
  Math.min(Math.max(group.x - scroll, edge), group.x + group.w - scroll - w);
