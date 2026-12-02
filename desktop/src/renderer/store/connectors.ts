// What the Connectors page keeps for as long as the main window is open, one store per window: the
// disconnects waiting out their thirty seconds, and the files the rep handed Atlas.
//
// A disconnect waits thirty seconds before it goes (old Atlas apps/desktop/src/renderer/paper/
// held-disconnect.ts; old Atlas ADR-1782). It deletes the stored sign-in or key, and nothing brings
// that back, so the press is held here: the tile reads "Disconnecting" with Undo, and only when the
// window runs out does it reach Atlas. Undo inside the window means nothing was sent; once it has
// gone, the tile still reads "Disconnecting", without Undo, until Atlas answers. The window closing
// inside the thirty seconds sends it at once: the rep already chose.
//
// The files handed in (old Atlas ConnectorsScreen.tsx `IMPORTS`) are listed newest first, so
// leaving the page and coming back still shows what Atlas read from each.
import { atom, map } from "nanostores";
import { createContext, use } from "react";
import { UNDO_MS } from "../components/toast";
import { type Cancel, after } from "../lib/timers";

/** Waiting: Undo still takes it back. Going: it reached Atlas, which hasn't answered yet. */
export type Held = "waiting" | "going";

/** A file handed to Atlas, and what Atlas read from it. */
export interface Handed {
  name: string;
  /** When, as a clock: "10:31 am". */
  at: string;
  said: string;
}

export interface ConnectorsStore {
  /** The connectors whose disconnect is held. */
  $held: ReturnType<typeof map<Record<string, Held | undefined>>>;
  /** Holds a connector's disconnect, then sends it. False (and nothing held) when its disconnect is
   * already held: a second press is not a second delete. */
  hold(id: string, send: () => Promise<void>): boolean;
  /** Takes it back inside the window: nothing was sent. False when it already went. */
  undo(id: string): boolean;
  /** The window is going away: every waiting disconnect goes now. */
  flush(): void;
  /** The window is gone without a choice made (a test's teardown): nothing goes. */
  drop(): void;
  /** The files handed in, newest first. */
  $handed: ReturnType<typeof atom<Handed[]>>;
  hand(file: Handed): void;
}

export function createConnectorsStore(): ConnectorsStore {
  const $held = map<Record<string, Held | undefined>>({});
  const waiting = new Map<string, { cancel: Cancel; send: () => Promise<void> }>();
  const go = (id: string) => {
    const held = waiting.get(id);
    if (!held) return;
    held.cancel();
    waiting.delete(id);
    $held.setKey(id, "going");
    void held.send().finally(() => $held.setKey(id, undefined));
  };
  const $handed = atom<Handed[]>([]);
  return {
    $held,
    hold: (id, send) => {
      if ($held.get()[id]) return false;
      waiting.set(id, { cancel: after(UNDO_MS, () => go(id)), send });
      $held.setKey(id, "waiting");
      return true;
    },
    undo: (id) => {
      const held = waiting.get(id);
      if (!held) return false;
      held.cancel();
      waiting.delete(id);
      $held.setKey(id, undefined);
      return true;
    },
    flush: () => {
      for (const id of [...waiting.keys()]) go(id);
    },
    drop: () => {
      for (const { cancel } of waiting.values()) cancel();
      waiting.clear();
    },
    $handed,
    hand: (file) => $handed.set([file, ...$handed.get()]),
  };
}

export const ConnectorsContext = createContext<ConnectorsStore | null>(null);

export function useConnectorsStore(): ConnectorsStore {
  const store = use(ConnectorsContext);
  if (!store) throw new Error("useConnectorsStore outside the main window");
  return store;
}
