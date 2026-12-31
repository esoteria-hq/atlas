// What the week strip and the cards under it show together: whose runs are lit, runs that would
// stand there if something were added, and the time a run is being moved to. The strip and each
// card read only their own part, so a pull redraws one card.
import { atom } from "nanostores";
import { useSyncExternalStore } from "react";
import type { Clock, Looks } from "./runs-ahead";

export interface Ghost extends Looks {
  readonly id: string;
  readonly name: string;
  readonly cron: string;
}

interface Pull {
  readonly id: string;
  readonly clock: Clock;
  /** Where the run in the hand stands; absent when it is set from its note. */
  readonly at?: number;
  /** Let go and on its way to Atlas. */
  readonly saving?: boolean;
}

export const $lit = atom<string | null>(null);
export const $ghost = atom<Ghost | null>(null);
export const $pull = atom<Pull | null>(null);

/** The routine whose run has its note open: lit until that closes. */
export const $noted = atom<string | null>(null);

const litNow = () => $noted.get() ?? $lit.get();
const onLit = (changed: () => void) => {
  const stop = [$noted.listen(changed), $lit.listen(changed)];
  return () => stop.forEach((each) => each());
};

export const useLit = () => useSyncExternalStore(onLit, litNow, () => null);

export const useIsLit = (id: string): boolean =>
  useSyncExternalStore(
    onLit,
    () => litNow() === id,
    () => false,
  );

export const usePullOf = (id: string): Pull | null =>
  useSyncExternalStore(
    (changed) => $pull.listen(changed),
    () => {
      const pull = $pull.get();
      return pull?.id === id ? pull : null;
    },
    () => null,
  );

/** Lights `id`'s runs and card, and shows `ghost`'s runs, while the pointer or the keyboard is on
 * it. */
export function lights(id: string, ghost: Ghost | null = null) {
  const on = () => {
    if ($lit.get() === id && $ghost.get()?.id === ghost?.id) return;
    $lit.set(id);
    $ghost.set(ghost);
  };
  const off = () => {
    if ($lit.get() === id) $lit.set(null);
    // Whether or not it still has one: it may have been switched on in between.
    if ($ghost.get()?.id === id) $ghost.set(null);
  };
  // By the pointer's own moves: a card the lane slides under a resting pointer isn't pointed at.
  const byKeys = () => {
    if (document.documentElement.dataset.keyboard !== undefined) on();
  };
  return { onPointerMove: on, onPointerLeave: off, onFocus: byKeys, onBlur: off };
}

/** Nothing stays lit once the page is gone: the strip's own ref, which React calls as it goes. */
export const clearedAsItGoes = () => () => {
  $lit.set(null);
  $noted.set(null);
  $ghost.set(null);
  $pull.set(null);
};
