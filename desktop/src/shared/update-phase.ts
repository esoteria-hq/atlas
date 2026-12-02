// Where a desktop update stands: its phases and the moves main's updater may make between them,
// and the one reading of "ready to install" every update control shares.
import type { UpdateState } from "../preload/bridge";

export type UpdatePhase =
  "idle" | "checking" | "downloading" | "ready" | "verifying" | "installing" | "failed";

/** From each phase, the phases the updater may move to. Failing is a move from anywhere: the
 * native updater reports its errors whenever they come, so a check under way may go on from
 * "failed". A check from "ready" stays there while it runs, so Restart to update never goes away
 * for a check that finds the same build. */
const MOVES: Record<UpdatePhase, readonly UpdatePhase[]> = {
  idle: ["checking"],
  checking: ["idle", "downloading"],
  downloading: ["ready"],
  ready: ["downloading", "idle", "verifying"],
  verifying: ["installing"],
  installing: [],
  failed: ["checking", "idle", "downloading", "ready"],
};

/** Whether the updater may go from `from` to `to`; staying where it is always may. */
export function canMove(from: UpdatePhase, to: UpdatePhase): boolean {
  return from === to || to === "failed" || MOVES[from].includes(to);
}

/** A newer build is downloaded and verified, and this build can install it: Restart to update. */
export function readyToInstall(state: UpdateState | null): boolean {
  return !!state?.available && state.canUpdate && state.phase === "ready";
}
