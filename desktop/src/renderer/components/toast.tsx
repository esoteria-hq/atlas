// Toasts (old Atlas apps/desktop/src/renderer/components/atlas/Toast.tsx; old Atlas ADR-1052 and
// ADR-2088): one compact notification at the bottom right, fired from anywhere with `toast()`,
// risen above any box pinned at the window's foot under it (`useToastFloor`) so it covers none of
// its keys.
// A new message replaces the one showing, but each keeps its own deadline: replacing the words
// never cancels another toast's `onExpire`. Undo dismisses at once and runs its action instead.
// A toast with Undo goes through `toastWithUndo`, which also puts the Undo on ⌘Z's stack
// (`store/undo.ts`), so a newer toast never makes it unreachable.
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import { dropUndo, dropUndoSlot, pushUndo } from "../store/undo";
import { Button } from "./ui/button";
import { keyedTimers, useTimer } from "../lib/timers";

export interface ToastOptions {
  /** A later toast in the same slot also cancels this one's deadline. */
  slot?: string;
  /** The one button a toast may carry, usually Undo. */
  action?: { label: string; onClick: () => void };
  /** Runs at the deadline unless the action was pressed or the slot superseded it. */
  onExpire?: () => void;
  /** This toast's own life; an Undo needs its whole window. */
  ms?: number;
}

interface ToastSpec extends ToastOptions {
  id: number;
  message: string;
}

const listeners = new Set<(spec: ToastSpec) => void>();
/** The host's press, by toast id: true when that toast was still waiting and its action ran. */
const pressers = new Set<(id: number) => boolean>();
let nextId = 1;

/** Fire a toast from anywhere in the main window; returns its id. */
export function toast(message: string, options: ToastOptions = {}): number {
  const spec = { id: nextId++, message, ...options };
  if (spec.slot) dropUndoSlot(spec.slot);
  for (const listener of listeners) listener(spec);
  return spec.id;
}

/** A toast whose Undo is also on ⌘Z's stack, named for what it takes back (`label`: "Remove tag",
 * read "Undo Remove tag" in the Edit menu). The toast's words, button and time are as `toast`
 * gives them; whichever of the button or ⌘Z comes first undoes it, once. */
export function toastWithUndo(
  message: string,
  undo: { label: string; run: () => void },
  options: Omit<ToastOptions, "action"> = {},
): void {
  const ms = options.ms ?? UNDO_MS;
  const key = `toast:${nextId}`;
  const id = toast(message, {
    ...options,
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
    until: Date.now() + ms,
    ...(options.slot !== undefined && { slot: options.slot }),
    undo: () => {
      // As if its button were pressed: the toast goes, its deadline is canceled, it runs once.
      if ([...pressers].some((press) => press(id))) return;
      dropUndo(key);
      undo.run();
    },
  });
}

/** How long a toast stays when it names no time of its own. */
const TOAST_MS = 3200;

/** A toast with Undo stays this long: an Undo needs its whole window. */
export const UNDO_MS = 30_000;

/** The words of a hidden status line (`role="status"`) that go as a toast does: said once, then
 * cleared, so a later change that says nothing there never leaves them standing (a "Restored: …"
 * still found after a Forget, verification 2026-11-07). `say` replaces any words still there. */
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

/** The boxes pinned at the window's foot that toasts rise above, and who hears when they change. */
const floors = new Set<HTMLElement>();
const floorChanges = new Set<() => void>();

/** A box pinned at the window's foot (the chat's message box, a page's ask box, a drawer's keys):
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

/** A toast's gap to the window's foot, or to the box it rises above. */
const FOOT_GAP = 12;
const FLOOR_GAP = 8;
/** Where the toast host sits across the window: this far in from its right edge, this wide at
 * most, and never nearer its left edge than it is to its right. */
const TOAST_INSET = 16;
const TOAST_WIDTH = 320;

/** How far above the window's foot a toast sits: over the highest floor under it on screen. A
 * floor beside it (the message box with the side pane open), hidden, or scrolled out of the
 * window holds nothing up. */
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
  return top < height ? height - top + FLOOR_GAP : FOOT_GAP;
}

/** The lift, measured while a toast shows and again as the window or a floor changes size. */
function useToastLift(showing: boolean): number {
  const [lift, setLift] = useState(FOOT_GAP);
  useLayoutEffect(() => {
    if (!showing) return;
    const measure = () => setLift(toastLift());
    const sized = new ResizeObserver(measure);
    const watch = () => {
      sized.disconnect();
      for (const floor of floors) sized.observe(floor);
      measure();
    };
    watch();
    floorChanges.add(watch);
    window.addEventListener("resize", measure);
    return () => {
      floorChanges.delete(watch);
      sized.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [showing]);
  return lift;
}

export function ToastHost() {
  const [item, setItem] = useState<ToastSpec | null>(null);
  const lift = useToastLift(item !== null);
  const showing = useRef<ToastSpec | null>(null);
  const press = useRef<(spec: ToastSpec) => void>(() => undefined);

  useEffect(() => {
    const pending = new Map<number, ToastSpec>();
    const timers = keyedTimers<number>();
    const clear = (id: number) => {
      timers.cancel(id);
      pending.delete(id);
    };
    const dismiss = (id: number) => {
      // An earlier deadline can't take down the toast that replaced it.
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
    };
    // ⌘Z on a toast's Undo, showing or replaced: it runs as long as its deadline hasn't.
    const pressById = (id: number) => {
      const held = pending.get(id);
      if (!held) return false;
      clear(id);
      dismiss(id);
      held.action?.onClick();
      return true;
    };
    listeners.add(onToast);
    pressers.add(pressById);
    return () => {
      listeners.delete(onToast);
      pressers.delete(pressById);
      timers.cancelAll();
      showing.current = null;
      press.current = () => undefined;
    };
  }, []);

  return (
    <div
      aria-live="polite"
      aria-atomic="true"
      style={{
        bottom: lift,
        right: TOAST_INSET,
        width: `min(${TOAST_WIDTH}px, calc(100vw - ${2 * TOAST_INSET}px))`,
      }}
      className="pointer-events-none fixed z-80 flex flex-col items-end"
    >
      {item && (
        <div
          role="status"
          // A raised paper line, not a black slab over the page (REDESIGN-R5 15.19, R26).
          className="toast pointer-events-auto flex min-h-11 w-full animate-toast-in motion-reduce:animate-none items-center gap-3 rounded-[10px] bg-paper-2 py-1.5 pr-1.5 pl-4 text-meta text-ink shadow-(--shadow-pop)"
        >
          <span className="min-w-0 text-pretty">{item.message}</span>
          {item.action && (
            <Button
              variant="ghost"
              size="sm"
              className="ml-auto flex-none"
              aria-label={`${item.action.label}: ${item.message.replace(/\.$/, "")}`}
              onClick={() => press.current(item)}
            >
              {item.action.label}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
