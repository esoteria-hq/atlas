// Setting Atlas up on this computer at its first launch
// (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md).

/** Whether Atlas can run on this computer itself: install.sh on a Mac or Linux, install.ps1 on Windows. */
export function runsHere(platform: string): boolean {
  return platform === "darwin" || platform === "linux" || platform === "win32";
}

/** Why Atlas runs but can't browse yet (the installer's exit 10): its words, and the command that
 * fixes it when there is one. */
export interface NoBrowser {
  readonly says: string;
  readonly command: string | null;
}

/** How far setting Atlas up here got: not started; running, at the installer's last step (its
 * `--machine` step id, null before the first); done, with why Atlas can't browse when its own
 * Chrome didn't start; or failed with the installer's exit code (null when it didn't start or was
 * stopped). */
export type SetUp =
  | { readonly phase: "idle" }
  | { readonly phase: "running"; readonly step: string | null }
  | { readonly phase: "done"; readonly browser?: NoBrowser }
  | { readonly phase: "failed"; readonly code: number | null };

/** A plan the user already pays for, reached through their own program: Claude through Claude
 * Code, ChatGPT through Codex; the names are the engine's (`model_key.use_subscription`). */
export type PlanName = "claude" | "chatgpt";

/** The plan's program on this computer: not installed, installed but not signed in to the plan
 * (a key's sign-in counts as not), or signed in to it. */
export type PlanProgram = "missing" | "signed-out" | "signed-in";

export type PlanStep = "done" | "failed" | "cancelled";

/** Bringing a Self-hosted Atlas up to this app's version after an update
 * (docs/adr/2026-12-01-an-updated-mac-app-updates-the-self-hosted-atlas-it-runs-on.md). `to` is the
 * app's version, a step is the installer's `--machine` step id, and an exit code is null when it
 * didn't start or was stopped. */
export type EngineUpdate =
  | { readonly phase: "none" }
  | { readonly phase: "waiting"; readonly to: string }
  | { readonly phase: "running"; readonly to: string; readonly step: string | null }
  | { readonly phase: "failed"; readonly to: string; readonly code: number | null };
