// What the Connectors page keeps while the main window is open: held disconnects and the files
// handed
// in (the held disconnect ported from old Atlas
// apps/desktop/src/renderer/paper/held-disconnect.ts).
import { atom, map } from "nanostores";
import { createContext, use } from "react";
import type { DropKind } from "../app/connectors/drop-words";
import { UNDO_MS } from "../components/toast";
import { type Cancel, after } from "../lib/timers";

/** Waiting: Undo still takes it back. Going: it reached Atlas, which hasn't answered yet. */
export type Held = "waiting" | "going";

export interface Handed {
  kind: DropKind;
  name: string;
  /** When, as a clock: "10:31 am". */
  at: string;
  said: string;
}

export interface ConnectorsStore {
  $held: ReturnType<typeof map<Record<string, Held | undefined>>>;
  /** Holds a connector's disconnect, then sends it. False (and nothing held) when its disconnect is
   * already held: a second press is not a second delete. */
  hold(id: string, send: () => Promise<void>): boolean;
  /** Takes it back inside the window: nothing was sent. False when it already went. */
  undo(id: string): boolean;
  /** The window is going away: every waiting disconnect goes now. */
  flush(): void;
  /** The window is gone without a choice made: nothing goes. */
  drop(): void;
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
