// The main window's update store: install and retry state, and what the rail's update card was
// told.
import { atom, type ReadableAtom } from "nanostores";
import { createContext, use, useEffect } from "react";
import type { AtlasBridge, UpdateState } from "../../preload/bridge";
import type { ReleaseChannel } from "../../shared/client-version";
import { dayKeyOf } from "../lib/time";
import { keepUpdateCard, readUpdateCard, type UpdateCardKept } from "./update-card";

export interface Install {
  busy: boolean;
  stopping: boolean;
  moving: boolean;
  /** Why the last press didn't start, in main's words. */
  failure: string | null;
}

const IDLE_INSTALL: Install = { busy: false, stopping: false, moving: false, failure: null };

/** What the rail's update card was told: what is kept, as this window opened on it (so the
 * "You're on Atlas" card it shows stays until closed, though it is kept as shown at once), and
 * whether the user closed that card. */
export type CardTold = UpdateCardKept & { arrivalClosed: boolean };

export interface UpdateStore {
  /** Main's answer; null until it has one. */
  $state: ReadableAtom<UpdateState | null>;
  $install: ReadableAtom<Install>;
  $card: ReadableAtom<CardTold>;
  /** Asks main once and follows its pushes; returns the stop. */
  start(): () => void;
  install(): Promise<void>;
  stopAndInstall(): Promise<void>;
  moveToApplications(): Promise<void>;
  check(): Promise<void>;
  setChannel(channel: ReleaseChannel): Promise<void>;
  /** Later on the ready card: away until tomorrow, on this computer's clock. */
  later(version: string, now?: Date): void;
  /** The first launch's card for `version` is on screen: it never shows again after this window. */
  arrivalShown(version: string): void;
  closeArrival(): void;
}

export function createUpdateStore(updates: AtlasBridge["updates"]): UpdateStore {
  const $state = atom<UpdateState | null>(null);
  const $install = atom<Install>(IDLE_INSTALL);
  const $card = atom<CardTold>({ ...readUpdateCard(), arrivalClosed: false });
  return {
    $state,
    $install,
    $card,
    start: () => {
      let pushed = false;
      const off = updates.onState((state) => {
        pushed = true;
        const was = $state.get();
        $state.set(keepLanded(was, state));
        if (state.phase === "failed")
          $install.set({
            ...IDLE_INSTALL,
            failure: state.error ?? "The update could not finish.",
          });
        else if (state.phase === "waiting") $install.set(IDLE_INSTALL);
        else if (
          state.phase === "ready" &&
          !state.error &&
          was?.phase === "failed" &&
          $install.get().failure !== null
        )
          $install.set(IDLE_INSTALL);
      });
      updates
        .state()
        .then((state) => {
          if (!pushed) $state.set(state);
        })
        .catch(() => undefined);
      return off;
    },
    later: (version, now = new Date()) => {
      const later = { version, day: dayKeyOf(now) };
      keepUpdateCard({ ...readUpdateCard(), later });
      $card.set({ ...$card.get(), later });
    },
    arrivalShown: (version) => {
      const kept = readUpdateCard();
      if (kept.arrived !== version) keepUpdateCard({ ...kept, arrived: version });
    },
    closeArrival: () => $card.set({ ...$card.get(), arrivalClosed: true }),
    check: async () => {
      $install.set(IDLE_INSTALL);
      await updates.check();
    },
    setChannel: async (channel) => {
      if (!updates.setChannel) return;
      $install.set(IDLE_INSTALL);
      const next = await updates.setChannel(channel);
      $state.set(next);
    },
    install: async () => {
      const current = $install.get();
      if (current.busy || current.stopping || current.moving) return;
      $install.set({ ...IDLE_INSTALL, busy: true });
      let refused: string | null;
      try {
        refused = await updates.install();
      } catch (error) {
        refused = error instanceof Error ? error.message : "The update could not start.";
      }
      if (refused !== null) $install.set({ ...IDLE_INSTALL, failure: refused });
    },
    stopAndInstall: async () => {
      const current = $install.get();
      if (current.stopping || current.moving || !updates.stopAndInstall) return;
      $install.set({ ...IDLE_INSTALL, busy: true, stopping: true });
      let refused: string | null;
      try {
        refused = await updates.stopAndInstall();
      } catch (error) {
        refused = error instanceof Error ? error.message : "The update could not start.";
      }
      if (refused !== null) $install.set({ ...IDLE_INSTALL, failure: refused });
    },
    moveToApplications: async () => {
      if ($install.get().moving || !updates.moveToApplications) return;
      $install.set({ ...IDLE_INSTALL, busy: true, moving: true });
      let refused: string | null;
      try {
        refused = await updates.moveToApplications();
      } catch (error) {
        refused =
          error instanceof Error
            ? error.message
            : "Move Atlas to the Applications folder manually, then reopen Atlas.";
      }
      if (refused !== null) $install.set({ ...IDLE_INSTALL, failure: refused });
    },
  };
}

/** An offline check preserves the known release while accepting new phase and compatibility state. */
export function keepLanded(was: UpdateState | null, next: UpdateState): UpdateState {
  return next.latest === null && was && was.latest !== null
    ? {
        ...was,
        ...next,
        latest: was.latest,
        available: was.available,
        tooOld: next.minVersion ? next.tooOld : was.tooOld,
      }
    : next;
}

export const UpdateContext = createContext<UpdateStore | null>(null);

export function useUpdateStore(): UpdateStore {
  const store = use(UpdateContext);
  if (!store) throw new Error("useUpdateStore outside the main window");
  return store;
}

/** Keeps the first launch's card for `version` as shown while it is on screen (null: it isn't),
 * so it shows no more after this window. */
export function useShownArrival(version: string | null): void {
  const { arrivalShown } = useUpdateStore();
  useEffect(() => {
    if (version) arrivalShown(version);
  }, [version, arrivalShown]);
}

/** Starts the desktop update store listener while mounted. */
export function useStartUpdates(update: Pick<UpdateStore, "start">): void {
  useEffect(() => update.start(), [update]);
}
