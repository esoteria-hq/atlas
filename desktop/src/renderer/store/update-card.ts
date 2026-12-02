// What the rail's update card keeps on this computer: the version the user put off with Later and
// the day they did, so the card stays away for the rest of that day across restarts, and the
// version whose first launch has shown its "You're on Atlas" card, so it shows once. The one owner
// of its key (stored-values.json); the window's update store (store/update.ts) reads and writes it.
import { isRecord, readJson } from "../../shared/narrow";
import { keep, readKept } from "./kept";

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
