// The hand on Home's row (app/home/home-row.tsx): it takes hold of it and throws it, a wheel moves
// it, and it comes to rest with a leaf at its start. Focus and the clock bring their leaf into
// view, and a press on the open page puts away what stands over the row.
import { type RefObject, useEffect, useRef } from "react";
import { atRest, overlaid } from "./use-roving-list";
import { $boxOpen } from "../store/atlas-box";
import { $lifted, $scrubbing } from "../store/home-day";
import { isStill } from "../lib/is-still";
import { prefersReducedMotion } from "../lib/reduced-motion";
import { type Cancel, nextFrame } from "../lib/timers";

/** What a leaf opened to: its own card, or the needs list's (app/needs/NeedsList.tsx). */
export const OPENED = ".home-stage, [data-need]";
/** Each place in the row. */
export const SEAT = "li, .home-rest > *";
/** Less than this and it was a press, not a pull. */
const SLOP_PX = 5;
/** How far a throw carries, in ms of the speed it was let go at. */
const CARRY_MS = 260;
const GLIDE = 0.16;
/** A wheel's click is this big or bigger; fingers move in smaller steps. */
const CLICK_PX = 40;
/** How long a row come back to waits for its leaves, to stand where it was left. */
const LATE_MS = 1_500;

/** How many frames the card that takes a settled one's place has to come. */
const CARD_FRAMES = 24;
const LATE_FRAMES = 160;

/** How far along the row was left. */
let leftAt = 0;

/** Closes what is open over the row, as Escape does. */
export const putAway = () =>
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));

/** Whether the cursor is in the box to ask in, where what closes meanwhile leaves it. */
export const inAskBox = (): boolean => document.activeElement?.closest("[data-ask-float]") != null;

/** The same, for a press that opens another thing: focus stays on what was pressed, where a card
 * that closes would take it back to its own leaf. */
export function putAwayFor(pressed: Element | null): void {
  if (!(pressed instanceof HTMLElement)) {
    putAway();
    return;
  }
  pressed.blur();
  putAway();
  pressed.focus({ preventScroll: true });
}

/** Moves the row by hand, wheel and focus, and tells what opens where it opens from. */
export function useRowHand(lane: RefObject<HTMLDivElement | null>, comingBack: boolean): void {
  const back = useRef(comingBack);
  useEffect(() => {
    const node = lane.current;
    const page = node?.closest<HTMLElement>("[data-home]");
    if (!node || !page) return;
    let to: number | null = null;
    let frame: Cancel | null = null;
    let held: { x: number; from: number; pulled: boolean } | null = null;
    let track: { x: number; at: number }[] = [];
    let swallow = false;

    const most = () => node.scrollWidth - node.clientWidth;
    const gutter = () => Number.parseFloat(getComputedStyle(node).paddingLeft) || 0;
    const seats = () =>
      [...node.querySelectorAll<HTMLElement>(SEAT)].filter((seat) => !seat.closest(OPENED));
    const step = () => {
      frame = null;
      if (to === null) return;
      const left = to - node.scrollLeft;
      if (Math.abs(left) < 1) {
        node.scrollLeft = to;
        to = null;
        return;
      }
      node.scrollLeft += Math.abs(left) < 6 ? Math.sign(left) : left * GLIDE;
      frame = nextFrame(step);
    };
    const go = (x: number) => {
      to = Math.max(0, Math.min(most(), Math.round(x)));
      if (prefersReducedMotion()) {
        node.scrollLeft = to;
        to = null;
      } else if (!frame) frame = nextFrame(step);
    };
    /** The place nearest `x` with a leaf at the row's start. */
    const settled = (x: number): number => {
      if (x >= most() - 2) return x;
      const start = node.getBoundingClientRect().left - node.scrollLeft + gutter();
      const edges = seats().map((seat) => seat.getBoundingClientRect().left - start);
      return edges.reduce((a, b) => (Math.abs(b - x) < Math.abs(a - x) ? b : a), 0);
    };
    const show = (seat: Element) => {
      const box = seat.getBoundingClientRect();
      const view = node.getBoundingClientRect();
      const room = Math.min(gutter(), 48);
      const at = to ?? node.scrollLeft;
      const moved = node.scrollLeft - at;
      if (box.left + moved < view.left + room) go(at + box.left + moved - view.left - gutter());
      else if (box.right + moved > view.right - room)
        go(at + box.right + moved - view.right + gutter());
    };

    const down = (event: PointerEvent) => {
      swallow = false;
      const on = event.target instanceof Element ? event.target : null;
      const seat = on?.closest(SEAT);
      if (seat && !on?.closest(OPENED)) opensFrom(page, seat);
      if (event.button !== 0 || event.pointerType === "touch" || on?.closest(OPENED)) return;
      if (most() < 2) return;
      to = null;
      held = { x: event.clientX, from: node.scrollLeft, pulled: false };
      track = [{ x: event.clientX, at: event.timeStamp }];
    };
    const move = (event: PointerEvent) => {
      if (!held) return;
      const by = event.clientX - held.x;
      if (!held.pulled && Math.abs(by) < SLOP_PX) return;
      held.pulled = true;
      page.dataset.pulling = "";
      node.scrollLeft = held.from - by;
      track = [...track.slice(-5), { x: event.clientX, at: event.timeStamp }];
    };
    const up = (event: PointerEvent) => {
      const was = held;
      held = null;
      if (!was?.pulled) return;
      swallow = true;
      delete page.dataset.pulling;
      const first = track.find((one) => event.timeStamp - one.at < 90);
      const last = track.at(-1);
      const ms = first && last ? last.at - first.at : 0;
      const speed = first && last && ms > 0 ? (last.x - first.x) / ms : 0;
      go(settled(Math.max(0, Math.min(most(), node.scrollLeft - speed * CARRY_MS))));
    };
    const click = (event: MouseEvent) => {
      if (!swallow) return;
      swallow = false;
      event.preventDefault();
      event.stopPropagation();
    };
    const wheel = (event: WheelEvent) => {
      if (event.ctrlKey || event.defaultPrevented) return;
      // The row holds still under what stands open over it.
      if (page.querySelector(OPENED)) {
        if (!(event.target instanceof Element && event.target.closest(OPENED)))
          event.preventDefault();
        return;
      }
      if (Math.abs(event.deltaX) >= Math.abs(event.deltaY)) {
        to = null;
        return;
      }
      const main = page.closest("main");
      const goesDown = !!main && main.scrollHeight > main.clientHeight + 1;
      if (goesDown || most() < 2) return;
      event.preventDefault();
      const by = event.deltaMode === 1 ? event.deltaY * 32 : event.deltaY;
      if (Math.abs(by) >= CLICK_PX) go((to ?? node.scrollLeft) + by * 1.4);
      else {
        to = null;
        node.scrollLeft += by;
      }
    };
    const focused = (event: FocusEvent) => {
      const on = event.target instanceof Element ? event.target : null;
      const seat = on?.closest(SEAT);
      if (!seat || held || on?.closest(OPENED)) return;
      opensFrom(page, seat);
      if (document.documentElement.dataset.keyboard !== undefined) show(seat);
    };
    // Right, with nothing focused, goes to the row, as down does in any list.
    const arrive = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "ArrowRight" || event.defaultPrevented || !atRest() || overlaid()) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const first = node.querySelector<HTMLElement>('[data-roving][tabindex="0"]');
      if (!first) return;
      event.preventDefault();
      first.focus({ preventScroll: true });
    };
    // A press on the open page puts away what stands over it, as with any window.
    const outside = (event: PointerEvent) => {
      const on = event.target instanceof Element ? event.target : null;
      if (event.button !== 0 || !on || !page.querySelector(OPENED)) return;
      // The room a card keeps round it for its shade is the open page too.
      const card = on.closest(OPENED);
      if (card && !on.closest(".card-frame, [role='group'], button, a")) {
        putAway();
        return;
      }
      if (on.closest(".leaf, .home-row li, button, a, [role], form")) return;
      putAway();
    };
    // The row moves as a leaf goes, and what comes under a hand that hasn't moved stays down until
    // it does. An arrival doesn't tell the two apart; the move that brought a hand comes right
    // after.
    const leafAt = (at: EventTarget | null) =>
      at instanceof Element ? at.closest<HTMLElement>(".home-leaf") : null;
    const comes = (event: PointerEvent) => {
      const leaf = leafAt(event.target);
      if (leaf && leaf !== leafAt(event.relatedTarget)) leaf.dataset.still = "";
    };
    const stirs = (event: PointerEvent) => {
      if (!isStill(event)) leafAt(event.target)?.removeAttribute("data-still");
    };
    const goes = (event: PointerEvent) => {
      const leaf = leafAt(event.target);
      if (leaf && leaf !== leafAt(event.relatedTarget)) leaf.removeAttribute("data-still");
    };
    // The clock pulled brings its leaf into view; let go, the row comes back with it.
    let home: number | null = null;
    const stopLifts = $lifted.listen((key) => {
      const seat = key && node.querySelector(`[data-list-key="${CSS.escape(key)}"]`);
      if (seat) show(seat);
    });
    const stopScrub = $scrubbing.listen((on) => {
      if (on) home = to ?? node.scrollLeft;
      else if (home !== null) go(home);
      if (!on) home = null;
    });
    // Reaching for Atlas puts away what stands open over the row, once the box has the cursor: it
    // keeps it (`inAskBox`).
    let away: Cancel | null = null;
    const stopBox = $boxOpen.listen((open) => {
      away?.();
      away = open
        ? nextFrame(() => page.querySelector(`${OPENED}, [data-fan]`) && putAway())
        : null;
    });
    // Come back to, it stands where it was left, once its leaves are drawn.
    let late: Cancel | null = null;
    const since = performance.now();
    const stand = () => {
      late = null;
      if (held || to !== null || node.scrollLeft > 0) return;
      if (most() >= leftAt) node.scrollLeft = leftAt;
      else if (performance.now() - since < LATE_MS) late = nextFrame(stand);
    };
    if (back.current && leftAt > 0) stand();
    // A leaf settled goes, and what had focus with it: the leaf now in its place takes it.
    interface Held {
      seat: Element;
      stack: Element | null;
      at: number;
      among: number;
      /** It was in the open card, whose place the next card may take. */
      card: boolean;
    }
    let last: Held | null = null;
    let waits: Cancel | null = null;
    const noted = (event: FocusEvent) => {
      const seat = event.target instanceof Element ? event.target.closest(SEAT) : null;
      const all = seats();
      const at = all.findIndex((one) => one === seat);
      const stack = seat?.closest(".home-group") ?? null;
      const among = all.filter((one) => stack?.contains(one)).findIndex((one) => one === seat);
      const card = event.target instanceof Element && !!event.target.closest(OPENED);
      last = seat && at >= 0 ? { seat, stack, at, among, card } : null;
    };
    /** To the card that is open, once it is there; null if none has come. */
    const toCard = (): boolean => {
      const card = page.querySelector(OPENED)?.querySelector<HTMLElement>("section[tabindex]");
      card?.focus({ preventScroll: true });
      return !!card;
    };
    const land = (tries: number) => {
      waits = null;
      if (!last || !atRest() || overlaid()) return;
      if (toCard()) {
        last = null;
        return;
      }
      // One that is open and has yet to draw what it says is waited for longer.
      const still = tries > 0 || (tries > -LATE_FRAMES && page.querySelector(OPENED) !== null);
      if (last.card && still) {
        waits = nextFrame(() => land(tries - 1));
        return;
      }
      const all = seats();
      // Its own stack first: the last row gone leaves it to the one over it.
      const { stack, at, among } = last;
      const mates = all.filter((one) => stack?.contains(one));
      const seat = mates[Math.min(among, mates.length - 1)] ?? all[Math.min(at, all.length - 1)];
      last = null;
      const stop =
        seat instanceof HTMLButtonElement ? seat : seat?.querySelector<HTMLElement>("button");
      stop?.focus({ preventScroll: true });
    };
    const gone = new MutationObserver(() => {
      if (last && !last.seat.isConnected && !waits) land(CARD_FRAMES);
    });
    gone.observe(node, { childList: true, subtree: true });
    node.addEventListener("focusin", noted);
    node.addEventListener("pointerover", comes);
    node.addEventListener("pointermove", stirs);
    node.addEventListener("pointerout", goes);
    node.addEventListener("pointerdown", down);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    node.addEventListener("click", click, true);
    node.addEventListener("focusin", focused);
    page.addEventListener("wheel", wheel, { passive: false });
    page.addEventListener("pointerdown", outside);
    window.addEventListener("keydown", arrive);
    return () => {
      frame?.();
      leftAt = node.scrollLeft;
      late?.();
      stopLifts();
      stopScrub();
      stopBox();
      away?.();
      gone.disconnect();
      waits?.();
      node.removeEventListener("focusin", noted);
      $lifted.set(null);
      node.removeEventListener("pointerover", comes);
      node.removeEventListener("pointermove", stirs);
      node.removeEventListener("pointerout", goes);
      node.removeEventListener("pointerdown", down);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      node.removeEventListener("click", click, true);
      node.removeEventListener("focusin", focused);
      page.removeEventListener("wheel", wheel);
      page.removeEventListener("pointerdown", outside);
      window.removeEventListener("keydown", arrive);
    };
  }, [lane]);
}

/** A card grows out of the leaf it was opened from. */
function opensFrom(page: HTMLElement, seat: Element): void {
  const box = seat.getBoundingClientRect();
  const whole = page.getBoundingClientRect();
  const off = box.left + box.width / 2 - (whole.left + whole.width / 2);
  page.style.setProperty("--opens-from", `${Math.round(off)}px`);
}
