// Setting Atlas up on this computer at its first launch
// (docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md).

/**
 * Whether Atlas can run on this computer itself: install.sh on a Mac or Linux, install.ps1 on
 * Windows.
 */
export function runsHere(platform: string): boolean {
  return platform === "darwin" || platform === "linux" || platform === "win32";
}

/** Why Atlas runs but can't browse yet (the installer's exit 10): its words, and the command that
 * fixes it when there is one. */
export interface NoBrowser {
  readonly says: string;
  readonly command: string | null;
}

/** Why Atlas can't run on this PC: install.ps1's reason on its exit 4's `failed` line, for each
 * one a PC's first launch can meet. */
const CANT_RUN_HERE = [
  "administrator",
  "windows-10-on-arm",
  "not-64-bit",
  "old-powershell",
  "no-user-folder",
] as const;
export type CantRunHere = (typeof CANT_RUN_HERE)[number];

export function cantRunHere(reason: string | undefined): CantRunHere | undefined {
  return CANT_RUN_HERE.find((known) => known === reason);
}

/** How far setting Atlas up here got: not started; running, at the installer's last step (its
 * `--machine` step id, null before the first) and the MB that step has downloaded so far once its
 * `progress` lines say; done, with why Atlas can't browse when its own Chrome didn't start; or
 * failed with the installer's exit code (null when it didn't start or was stopped), and on an
 * exit 4 why Atlas can't run here when the installer said. */
export type SetUp =
  | { readonly phase: "idle" }
  | { readonly phase: "running"; readonly step: string | null; readonly downloaded?: number }
  | { readonly phase: "done"; readonly browser?: NoBrowser }
  | {
      readonly phase: "failed";
      readonly code: number | null;
      readonly reason?: CantRunHere;
      readonly unstamped?: true;
    };

/** A plan the user already pays for, which Atlas reaches through their own program on this
 * computer: Claude through Claude Code, ChatGPT through Codex.
 * The names are the engine's (`model_key.use_subscription`). */
export type PlanName = "claude" | "chatgpt";

/** The plan's program on this computer: not installed, installed but not signed in to the plan
 * (a key's sign-in counts as not), or signed in to it. */
export type PlanProgram = "missing" | "signed-out" | "signed-in";

export type PlanStep = "done" | "failed" | "cancelled";

/** How Sign in on this computer ended: the app's Atlas here takes a key again; that Atlas didn't
 * answer, so nothing changed; or it couldn't be done here. */
export type SignInHere = "signed-in" | "unreachable" | "failed";

/** Where a plan's program signs in: its own folder, the login the user's terminal uses too, or
 * Atlas's own, for an account for Atlas alone (`model_key.use_subscription`'s `sign_in`). */
export type { SignInFolder } from "../contract/generated";

/** Whether a string is a 40-character lowercase git commit SHA. */
export const isCommitSha = (value: string): boolean => /^[0-9a-f]{40}$/.test(value);

/** Bringing a Self-hosted Atlas up to this app's version after an update
 * (docs/adr/2026-12-01-an-updated-mac-app-updates-the-self-hosted-atlas-it-runs-on.md).
 * `"checking"` covers the startup version probe on an installer-managed Atlas before the app knows
 * whether the engine needs updating. `to` is the app's version, a step is the installer's
 * `--machine` step id, `"updated"` marks that this session finished updating the engine to `to`,
 * and an exit code is null when it didn't start or was stopped. */
export type EngineUpdate =
  | { readonly phase: "none" }
  | { readonly phase: "checking" }
  | { readonly phase: "waiting"; readonly to: string }
  | { readonly phase: "running"; readonly to: string; readonly step: string | null }
  | { readonly phase: "updated"; readonly to: string }
  | {
      readonly phase: "failed";
      readonly to: string;
      readonly code: number | null;
      readonly unstamped?: true;
    };
