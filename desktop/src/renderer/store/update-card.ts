// What the rail's update card keeps on this computer: Later for today, and the version whose first
// launch's card has shown.
import { isRecord, readJson } from "../../shared/narrow";
import { holdKept, keep, readKept } from "./kept";

const KEY = "atlas.update.card";

export interface UpdateCardKept {
  /** A ready update the user pressed Later on, and the day (YYYY-MM-DD, this computer's). */
  later: { version: string; day: string } | null;
  /** The version whose first launch's card has been on screen. */
  arrived: string | null;
}

/** What was kept; nothing, for storage an older app or a broken copy wrote. */
export function readUpdateCard(): UpdateCardKept {
  const kept = readJson(readKept(KEY) ?? "null");
  if (!isRecord(kept)) return { later: null, arrived: null };
  const { later, arrived } = kept;
  return {
    later:
      isRecord(later) && typeof later.version === "string" && typeof later.day === "string"
        ? { version: later.version, day: later.day }
        : null,
    arrived: typeof arrived === "string" ? arrived : null,
  };
}

export function keepUpdateCard(kept: UpdateCardKept): void {
  keep(KEY, JSON.stringify(kept));
}

/** Holds what this owner keeps across Sign out's emptying of the storage (store/sign-out.ts). */
export const holdUpdateCard = () => holdKept([KEY]);
