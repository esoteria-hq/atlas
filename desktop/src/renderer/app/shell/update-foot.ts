// Which update card the rail's foot shows, from where main's updater stands and what the card was
// told.
import type { UpdateState } from "../../../preload/bridge";
import type { ReleaseNotes } from "../../../shared/release-notes";
import type { EngineUpdate } from "../../../shared/self-hosting";
import type { CardTold } from "../../store/update";

export type UpdateCard =
  | { kind: "getting"; version: string; progress: number }
  | { kind: "failed"; version: string; error: string }
  | { kind: "move"; version: string }
  | { kind: "waiting"; version: string; notes: ReleaseNotes | null }
  | { kind: "ready"; version: string; notes: ReleaseNotes | null; installing: boolean }
  | { kind: "engine-waiting"; version: string }
  | { kind: "engine-updating"; version: string; step: string | null }
  | { kind: "arrived"; version: string; notes: ReleaseNotes };

export interface UpdateFoot {
  card: UpdateCard | null;
  waiting: boolean;
}

const NOTHING: UpdateFoot = { card: null, waiting: false };
const NO_ENGINE_UPDATE: EngineUpdate = { phase: "none" };

/** The foot for `state` on `today` (YYYY-MM-DD). */
export function updateFoot({
  state,
  told,
  today,
  folded,
  engine = NO_ENGINE_UPDATE,
  showEngineUpdating = true,
}: {
  state: UpdateState | null;
  told: CardTold;
  today: string;
  folded: boolean;
  engine?: EngineUpdate;
  showEngineUpdating?: boolean;
}): UpdateFoot {
  if (state?.tooOld) return NOTHING;
  const desktopCard = state ? desktopCardFor(state) : null;
  if (desktopCard) {
    if (desktopCard.kind === "ready" && !desktopCard.installing) {
      const away =
        folded || (told.later?.version === desktopCard.version && told.later.day === today);
      if (away) return { card: null, waiting: true };
    }
    return { card: folded ? null : desktopCard, waiting: false };
  }
  switch (engine.phase) {
    case "checking":
      return NOTHING;
    case "waiting":
      return {
        card: folded ? null : { kind: "engine-waiting", version: engine.to },
        waiting: false,
      };
    case "running":
      if (showEngineUpdating && !folded) {
        return {
          card: { kind: "engine-updating", version: engine.to, step: engine.step },
          waiting: false,
        };
      }
      return NOTHING;
    case "failed":
      return NOTHING;
    case "none":
    case "updated":
      break;
    default: {
      const _exhaustive: never = engine;
      return _exhaustive;
    }
  }
  if (!state) return NOTHING;
  const notes = state.currentNotes;
  if (state.justUpdated && notes && !told.arrivalClosed && told.arrived !== state.current) {
    return {
      card: folded ? null : { kind: "arrived", version: state.current, notes },
      waiting: false,
    };
  }
  return NOTHING;
}

function desktopCardFor(state: UpdateState): UpdateCard | null {
  const version = state.latest;
  if (!version || !state.available) return null;
  if (state.moveRequired) return { kind: "move", version };
  if (!state.canUpdate) return null;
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
    case "waiting":
      return {
        kind: "waiting",
        version,
        notes: state.latestNotes ?? null,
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
      return null;
    default: {
      const _exhaustive: never = phase;
      return _exhaustive;
    }
  }
}
