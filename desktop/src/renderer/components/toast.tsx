// Toasts: one compact notification at the bottom right, fired from anywhere with `toast()` (ported
// from old Atlas apps/desktop/src/renderer/components/atlas/Toast.tsx).
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import { dropUndo, dropUndoSlot, pushUndo } from "../store/undo";
import { Icon } from "./icon";
import { Button } from "./ui/button";
import { laidIn } from "../lib/laid-out";
import { keyedTimers, nextFrame, oneTimer, useTimer } from "../lib/timers";

export interface ToastOptions {
  /** A later toast in the same slot also cancels this one's deadline. */
  slot?: string;
  /** The one button a toast may carry, usually Undo. */
  action?: { label: string; onClick: () => void };
  /** Runs at the deadline unless the action was pressed or the slot superseded it. */
  onExpire?: () => void;
  /** How long the toast stays visible on screen (ms). */
  ms?: number;
}

type UndoToastOptions = Omit<ToastOptions, "action"> & {
  /** How long ⌘Z stays available on the undo stack (ms); defaults to `UNDO_MS`. */
  undoMs?: number;
};

interface ToastSpec extends ToastOptions {
  id: number;
  message: string;
}

const listeners = new Set<(spec: ToastSpec) => void>();
const pressers = new Set<(id: number) => boolean>();
const dismissers = new Set<(id: number) => void>();
let nextId = 1;

/** Dismiss a currently visible toast by the id returned from `toast()`. */
export function dismissToast(id: number): void {
  for (const dismissById of dismissers) dismissById(id);
}

/**
 * Fire a toast from anywhere in the main window; returns its id. A newer toast replaces it on
 * screen
 * but never cancels its `onExpire`. */
export function toast(message: string, options: ToastOptions = {}): number {
  const spec = { id: nextId++, message, ...options };
  if (spec.slot) dropUndoSlot(spec.slot);
  for (const listener of listeners) listener(spec);
  return spec.id;
}

/** A toast whose Undo is also on ⌘Z's stack, named for what it takes back (`label`: "Remove tag",
 * read "Undo Remove tag" in the Edit menu). Visible for `UNDO_TOAST_MS` (5 s) by default while
 * ⌘Z stays live for `UNDO_MS` (30 s); whichever of the button or ⌘Z comes first undoes it, once. */
export function toastWithUndo(
  message: string,
  undo: { label: string; run: () => void },
  options: UndoToastOptions = {},
): void {
  const { undoMs = UNDO_MS, ms = UNDO_TOAST_MS, ...toastOptions } = options;
  const key = `toast:${nextId}`;
  const id = toast(message, {
    ...toastOptions,
    ms,
    action: {
      label: "Undo",
      onClick: () => {
        dropUndo(key);
        undo.run();
      },
    },
  });
  pushUndo({
    key,
    label: undo.label,
    until: Date.now() + undoMs,
    ...(toastOptions.slot !== undefined && { slot: toastOptions.slot }),
    undo: () => {
      if ([...pressers].some((press) => press(id))) return;
      dropUndo(key);
      undo.run();
    },
  });
}

/** A plain confirmation toast with no Undo button, while still pushing the action onto ⌘Z's stack
 * for `UNDO_MS` (30 s). */
export function toastWithSilentUndo(
  message: string,
  undo: { label: string; run: () => void },
  options: UndoToastOptions = {},
): void {
  const { undoMs = UNDO_MS, ...toastOptions } = options;
  const key = `toast:${nextId}`;
  toast(message, toastOptions);
  pushUndo({
    key,
    label: undo.label,
    until: Date.now() + undoMs,
    ...(toastOptions.slot !== undefined && { slot: toastOptions.slot }),
    undo: () => {
      dropUndo(key);
      undo.run();
    },
  });
}

const TOAST_MS = 3200;

export const UNDO_TOAST_MS = 5_000;

export const UNDO_MS = 30_000;

/**
 * The words of a hidden status line that go as a toast does: said once, then cleared. `say`
 * replaces
 * any words still there. */
export function usePassingStatus(): [string, (words: string) => void] {
  const [said, setSaid] = useState("");
  const timer = useTimer();
  const say = (words: string) => {
    setSaid(words);
    if (words) timer.start(TOAST_MS, () => setSaid(""));
    else timer.cancel();
  };
  return [said, say];
}

const floors = new Set<HTMLElement>();
const floorChanges = new Set<() => void>();

/** A box pinned at the window's foot (the chat's message box, a lane's rule, a window's keys):
 * while it shows, a toast sits above it instead of over its keys. */
export function useToastFloor(ref: RefObject<HTMLElement | null>): void {
  useEffect(() => {
    const box = ref.current;
    if (!box) return;
    floors.add(box);
    for (const changed of floorChanges) changed();
    return () => {
      floors.delete(box);
      for (const changed of floorChanges) changed();
    };
  }, [ref]);
}

/** What stands open over Home: a card, or a stack's rows with its name over them. */
const OPEN_CARD = "[data-home] :is(.home-stage, .home-leaves [data-need])";
const OPEN_STACK = "[data-home] [data-fan] > :is(.home-leaves, .home-stack-name)";
/** What a notice would lie on there, and how much worse than bare page each is. */
const ON_HOME: readonly (readonly [string, number])[] = [
  ["[data-home-words] :is([data-clock], [data-half], [data-day]), [data-day-rule]", 6],
  ["[data-home-words] > div > :not([data-home-head], [data-under])", 6],
  [".home-ask:not([data-under]) button", 5],
  [".home-group:not([data-fan]) .home-leaf, .home-stack-name > b, .home-rest > *", 3],
  ["[data-page-orb]", 2],
  ["[data-top-bar] button", 8],
];
/** A card's room for its shade is no part of it. */
const CARD_ROOM = 32;
/** The least a notice can be and still say its words on two lines. */
const NARROWEST = 248;
const STEP_PX = 6;
const SETTLES_MS = 80;
/** A page has slid in (`page-in`, main-window.css) and drawn its keys. */
const ARRIVES_MS = 460;
const FOOT_GAP = 12;
const FLOOR_GAP = 8;
const TOAST_INSET = 16;
const TOAST_WIDTH = 320;

interface Place {
  lift: number;
  width: number;
}
type Box = Pick<DOMRect, "left" | "right" | "top" | "bottom">;

const shared = (a: Box, b: Box): number =>
  Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) *
  Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));

/** On Home, the lowest place that lies on nothing, narrower beside something where it must be, or
 * else on what matters least. */
function placeOverHome(): Place | null {
  const page = document.querySelector<HTMLElement>("[data-home]");
  if (!page) return null;
  const at = page.getBoundingClientRect();
  const card = page.querySelector<HTMLElement>(OPEN_CARD);
  const open: Box[] = [...document.querySelectorAll(OPEN_STACK)].map((one) =>
    one.getBoundingClientRect(),
  );
  if (card) {
    // Where it is laid: it may still be rising to its place.
    const { left, top } = laidIn(page, card);
    open.push({
      left: at.left + left + CARD_ROOM,
      right: at.left + left + card.offsetWidth - CARD_ROOM,
      top: at.top + top + CARD_ROOM,
      bottom: at.top + top + card.offsetHeight - CARD_ROOM,
    });
  }
  const right = window.innerWidth - TOAST_INSET;
  const things = ON_HOME.flatMap(([which, weight]) =>
    [...document.querySelectorAll(which)]
      .filter((one) => !one.closest("[data-under], [data-fan]"))
      .map((one) => ({ box: one.getBoundingClientRect(), weight })),
  );
  const full = Math.min(TOAST_WIDTH, window.innerWidth - 2 * TOAST_INSET);
  // As wide as it likes to be, or as the room beside something leaves it.
  const widths = [...open, ...things.map(({ box }) => box)]
    .map((box) => Math.floor(right - box.right - FOOT_GAP))
    .filter((width) => width >= NARROWEST && width < full);
  let best: (Place & { cost: number }) | null = null;
  for (const width of [full, ...new Set(widths.sort((a, b) => b - a))]) {
    const tall = width < full ? 2 * TOAST_HEIGHT - 32 : TOAST_HEIGHT;
    for (let lift = FOOT_GAP; lift + tall < window.innerHeight - 8; lift += STEP_PX) {
      const bottom = window.innerHeight - lift;
      const box = { left: right - width, right, top: bottom - tall - 4, bottom: bottom + 4 };
      const cost =
        open.reduce((sum, one) => sum + shared(box, one) * 10, 0) +
        things.reduce((sum, one) => sum + shared(box, one.box) * one.weight, 0);
      if (!best || cost < best.cost) best = { lift, width, cost };
      if (cost === 0) break;
    }
  }
  return best && { lift: best.lift, width: best.width };
}

function toastPlace(): Place {
  return placeOverHome() ?? { lift: toastLift(), width: TOAST_WIDTH };
}

function toastLift(): number {
  const height = window.innerHeight;
  const right = window.innerWidth - TOAST_INSET;
  const left = right - Math.min(TOAST_WIDTH, window.innerWidth - 2 * TOAST_INSET);
  let top = height;
  for (const floor of floors) {
    const box = floor.getBoundingClientRect();
    const under = box.left < right && box.right > left;
    if (under && box.height > 0 && box.top >= 0 && box.top < height) top = Math.min(top, box.top);
  }
  return clearOfKeys(top < height ? height - top + FLOOR_GAP : FOOT_GAP, left, right);
}

/** A toast's own height, and a little over it. */
const TOAST_HEIGHT = 52;
/** As far up a window as it looks for a place over none of the page's keys, a share of its height:
 * higher, it lies in the middle of what the user reads, which is worse than over a lane's arrow. */
const HIGHEST = 0.3;
/** Taller than this it is a card that opens, whose edge a toast may lie on. */
const TALLEST_KEY = 56;
const KEYS =
  "main :is(button, a[href], input, textarea, [role='switch']), [data-ask-float] :is(button, textarea)";

/** The lowest place, from `lift` up, where a toast covers no key of the page; with none, the one
 * that covers the fewest. */
function clearOfKeys(lift: number, left: number, right: number): number {
  const height = window.innerHeight;
  const keys = [...document.querySelectorAll<HTMLElement>(KEYS)]
    .map((key) => key.getBoundingClientRect())
    .filter(
      (box) =>
        box.width > 0 &&
        box.height > 0 &&
        box.height <= TALLEST_KEY &&
        box.left < right &&
        box.right > left,
    );
  const covered = (at: number) =>
    keys.filter((box) => box.bottom > height - at - TOAST_HEIGHT && box.top < height - at).length;
  const places = [lift, ...keys.map((box) => height - box.top + FLOOR_GAP)]
    .filter((at) => at >= lift && at <= height * HIGHEST)
    .sort((a, b) => a - b);
  let best = lift;
  let fewest = covered(lift);
  for (const at of places) {
    if (fewest === 0) break;
    const now = covered(at);
    if (now < fewest) [best, fewest] = [at, now];
  }
  return best;
}

function useToastPlace(showing: boolean): Place {
  const [place, setPlace] = useState<Place>({ lift: FOOT_GAP, width: TOAST_WIDTH });
  useLayoutEffect(() => {
    if (!showing) return;
    const measure = () => {
      const { lift, width } = toastPlace();
      setPlace((was) => (was.lift === lift && was.width === width ? was : { lift, width }));
    };
    // What it stands over changes meanwhile. The next card is of another height, and it looks again
    // at once. On another page it stays until that has slid in and drawn, and then moves once.
    const soon = oneTimer();
    const arrives = oneTimer();
    const pageNow = () => document.querySelector("main .page-in, main > *");
    let on = pageNow();
    const changed = new MutationObserver(() => {
      const now = pageNow();
      if (now !== on) {
        on = now;
        soon.cancel();
        arrives.start(ARRIVES_MS, measure);
      } else if (!arrives.armed() && !soon.armed()) soon.start(SETTLES_MS, measure);
    });
    const page = document.querySelector("[data-sheet]");
    if (page)
      changed.observe(page, { childList: true, subtree: true, attributeFilter: ["data-fan"] });
    const sized = new ResizeObserver(() => arrives.armed() || measure());
    const watch = () => {
      sized.disconnect();
      for (const floor of floors) sized.observe(floor);
    };
    watch();
    measure();
    // One page's foot goes as the next one's comes.
    const footChanged = () => {
      arrives.start(ARRIVES_MS, measure);
      watch();
    };
    floorChanges.add(footChanged);
    window.addEventListener("resize", measure);
    return () => {
      floorChanges.delete(footChanged);
      sized.disconnect();
      changed.disconnect();
      soon.cancel();
      arrives.cancel();
      window.removeEventListener("resize", measure);
    };
  }, [showing]);
  return place;
}

export function ToastHost() {
  const [item, setItem] = useState<ToastSpec | null>(null);
  const { lift, width } = useToastPlace(item !== null);
  const showing = useRef<ToastSpec | null>(null);
  const press = useRef<(spec: ToastSpec) => void>(() => undefined);
  const close = useRef<(spec: ToastSpec) => void>(() => undefined);

  useEffect(() => {
    const pending = new Map<number, ToastSpec>();
    const timers = keyedTimers<number>();
    const clear = (id: number) => {
      timers.cancel(id);
      pending.delete(id);
    };
    const dismiss = (id: number) => {
      if (showing.current?.id !== id) return;
      showing.current = null;
      setItem(null);
    };
    const onToast = (spec: ToastSpec) => {
      if (spec.slot) {
        for (const held of pending.values()) {
          if (held.slot === spec.slot) clear(held.id);
        }
      }
      showing.current = spec;
      setItem(spec);
      pending.set(spec.id, spec);
      timers.start(spec.id, spec.ms ?? TOAST_MS, () => {
        clear(spec.id);
        dismiss(spec.id);
        spec.onExpire?.();
      });
    };
    press.current = (spec) => {
      if (showing.current?.id !== spec.id) return;
      clear(spec.id);
      dismiss(spec.id);
      spec.action?.onClick();
      // Its key goes with it: a card open over Home has the keyboard then.
      nextFrame(() =>
        nextFrame(() => {
          if (document.activeElement !== document.body) return;
          document
            .querySelector<HTMLElement>(`${OPEN_CARD} section[tabindex]`)
            ?.focus({ preventScroll: true });
        }),
      );
    };
    close.current = (spec) => {
      if (showing.current?.id !== spec.id) return;
      if (!spec.onExpire) clear(spec.id);
      dismiss(spec.id);
    };
    const pressById = (id: number) => {
      const held = pending.get(id);
      if (!held) return false;
      clear(id);
      dismiss(id);
      held.action?.onClick();
      return true;
    };
    const dismissById = (id: number) => {
      clear(id);
      dismiss(id);
    };
    listeners.add(onToast);
    pressers.add(pressById);
    dismissers.add(dismissById);
    return () => {
      listeners.delete(onToast);
      pressers.delete(pressById);
      dismissers.delete(dismissById);
      timers.cancelAll();
      showing.current = null;
      press.current = () => undefined;
      close.current = () => undefined;
    };
  }, []);

  return (
    <div
      aria-live="polite"
      aria-atomic="true"
      style={{
        bottom: lift,
        right: TOAST_INSET,
        width: `min(${width}px, calc(100vw - ${2 * TOAST_INSET}px))`,
      }}
      className="pointer-events-none fixed z-80 flex flex-col items-end"
    >
      {item && (
        <div
          role="status"
          className="toast pointer-events-auto flex min-h-11 w-full animate-toast-in motion-reduce:animate-none items-center gap-3 rounded-[10px] bg-paper-2 py-1.5 pr-1.5 pl-4 text-meta text-ink shadow-(--shadow-pop)"
        >
          <span className="min-w-0 text-pretty">{item.message}</span>
          <div className="ml-auto flex flex-none items-center gap-0.5">
            {item.action && (
              <Button
                variant="ghost"
                size="sm"
                aria-label={`${item.action.label}: ${item.message.replace(/\.$/, "")}`}
                onClick={() => press.current(item)}
              >
                {item.action.label}
              </Button>
            )}
            <Button
              variant="faint"
              size="icon-xs"
              aria-label="Close notification"
              onClick={() => close.current(item)}
            >
              <Icon name="x" size="xs" />
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
