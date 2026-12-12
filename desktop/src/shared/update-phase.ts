// Where a desktop update stands: its phases, the moves main's updater may make, and "ready to
// install".
import type { UpdateState } from "../preload/bridge";

export type UpdatePhase =
  "idle" | "checking" | "downloading" | "ready" | "waiting" | "verifying" | "installing" | "failed";

// The native updater reports its errors whenever they come, so a check may go on from "failed".
const MOVES: Record<UpdatePhase, readonly UpdatePhase[]> = {
  idle: ["checking"],
  checking: ["idle", "downloading"],
  downloading: ["ready"],
  ready: ["downloading", "idle", "waiting", "verifying"],
  waiting: ["verifying", "ready"],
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
  return !!state?.available && state.canUpdate && !state.moveRequired && state.phase === "ready";
}
