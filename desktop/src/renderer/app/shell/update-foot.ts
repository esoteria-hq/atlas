// Which update card the rail's foot shows, from where main's updater stands and what the card was
// told (store/update.ts): one being fetched, one that failed, one ready to restart into, or, on
// the first launch of a version the updater installed, what it brought. Later puts a ready card
// away for the rest of the day; the update then waits in the account menu, with a dot on its row.
import type { UpdateState } from "../../../preload/bridge";
import type { ReleaseNotes } from "../../../shared/release-notes";
import type { CardTold } from "../../store/update";

export type UpdateCard =
  | { kind: "getting"; version: string; progress: number }
  | { kind: "failed"; version: string; error: string }
  /** `installing`: the restart is under way, so its key is busy. */
  | { kind: "ready"; version: string; notes: ReleaseNotes | null; installing: boolean }
  | { kind: "arrived"; version: string; notes: ReleaseNotes };

export interface UpdateFoot {
  card: UpdateCard | null;
  /** A ready update the card isn't showing (Later, or the rail folded): Restart to update waits
   * in the account menu, and its row wears the dot. */
  waiting: boolean;
}

const NOTHING: UpdateFoot = { card: null, waiting: false };

/** The foot for `state` on `today` (YYYY-MM-DD). The too-old notice takes the whole window
 * instead, so it has no card. A folded rail has no room for one: a ready update waits in the
 * menu, and nothing else shows. */
export function updateFoot({
  state,
  told,
  today,
  folded,
}: {
  state: UpdateState | null;
  told: CardTold;
  today: string;
  folded: boolean;
}): UpdateFoot {
  if (!state || state.tooOld) return NOTHING;
  const card = cardFor(state, told);
  if (card?.kind === "ready" && !card.installing) {
    const away = folded || (told.later?.version === card.version && told.later.day === today);
    if (away) return { card: null, waiting: true };
  }
  return { card: folded ? null : card, waiting: false };
}

function cardFor(state: UpdateState, told: CardTold): UpdateCard | null {
  const version = state.latest;
  if (version && state.available && state.canUpdate) {
    const phase = state.phase;
    switch (phase) {
      case "checking":
      case "downloading":
        return { kind: "getting", version, progress: state.progress ?? 0 };
      case "failed":
        return {
          kind: "failed",
          version,
          error: state.error ?? "The update could not finish. Try again.",
        };
      case "ready":
      case "verifying":
      case "installing":
        return {
          kind: "ready",
          version,
          notes: state.latestNotes ?? null,
          installing: phase !== "ready",
        };
      case "idle":
        break;
      default: {
        const _exhaustive: never = phase;
        return _exhaustive;
      }
    }
  }
  const notes = state.currentNotes;
  if (state.justUpdated && notes && !told.arrivalClosed && told.arrived !== state.current)
    return { kind: "arrived", version: state.current, notes };
  return null;
}
