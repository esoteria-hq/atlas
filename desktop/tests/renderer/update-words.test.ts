// Settings › Updates says where a newer build stands in its own line for each phase.
import { describe, expect, it } from "vitest";
import { updateWords } from "../../src/renderer/app/settings/UpdatesTab";
import type { UpdatePhase } from "../../src/shared/update-phase";
import { NO_UPDATER } from "./fake-settings";

const READY = "Ready to install. Restart Atlas or quit normally to finish.";
const PREPARING = "Saving your drafts and preparing the update.";

describe("Settings › Updates with a newer build out", () => {
  it.each<[UpdatePhase, string]>([
    ["idle", READY],
    ["checking", "Checking for updates."],
    ["downloading", "Downloading Atlas 0.5.0: 40%."],
    ["ready", READY],
    ["waiting", "Waiting for active work to finish…"],
    ["verifying", PREPARING],
    ["installing", PREPARING],
    ["failed", "The download was interrupted."],
  ])("phase %s reads %j", (phase, line) => {
    const state = {
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      checks: true,
      canUpdate: true,
      phase,
      progress: 40,
      error: phase === "failed" ? "The download was interrupted." : null,
    };
    expect(updateWords(state).sub).toBe(line);
  });
});

describe("Settings › Updates on a build that can't update itself", () => {
  const stuck = {
    ...NO_UPDATER,
    latest: "0.5.0",
    available: true,
    checks: true,
    canUpdate: false,
    phase: "idle" as const,
    progress: 0,
    error: null,
  };

  it("sends a self-hosted user to their install command, never a setup link", () => {
    expect(updateWords(stuck, { selfHosted: true }).sub).toBe(
      "This build can't update itself. Run Atlas's install command again.",
    );
  });

  it("keeps the hosted user's setup link", () => {
    expect(updateWords(stuck).sub).toBe(
      "This build can't update itself. Reinstall Atlas from the setup link esoteria sent you.",
    );
  });

  it("tells macOS users outside Applications to move Atlas before updating", () => {
    expect(updateWords({ ...stuck, canUpdate: true, phase: "ready", moveRequired: true }).sub).toBe(
      "Move Atlas to Applications to update",
    );
  });
});
