// Startup and update-time checks for moving packaged macOS Atlas into /Applications.
import { describe, expect, it, vi } from "vitest";
import {
  isOnReadOnlyVolume,
  moveToApplications,
  needsMoveToApplications,
  promptMoveToApplicationsIfNeeded,
  type MoveToApplicationsDeps,
} from "../../src/main/move-to-applications";

function deps(overrides: Partial<MoveToApplicationsDeps> = {}): MoveToApplicationsDeps {
  return {
    platform: "darwin",
    isPackaged: true,
    isVerifyRun: false,
    atlasHomeOverride: false,
    isInApplicationsFolder: () => false,
    moveToApplicationsFolder: vi.fn(() => true),
    showMessageBox: vi.fn(async () => ({ response: 0 })),
    showErrorBox: vi.fn(),
    isOnReadOnlyVolume: () => false,
    ...overrides,
  };
}

describe("promptMoveToApplicationsIfNeeded", () => {
  it("skips on non-macOS, unpackaged runs, verify runs, ATLAS_HOME overrides, and when already in Applications", async () => {
    const cases: Partial<MoveToApplicationsDeps>[] = [
      { platform: "linux" },
      { platform: "win32" },
      { isPackaged: false },
      { isVerifyRun: true },
      { atlasHomeOverride: true },
      { isInApplicationsFolder: () => true },
    ];
    for (const override of cases) {
      const d = deps(override);
      expect(await promptMoveToApplicationsIfNeeded(d)).toBe(false);
      expect(d.showMessageBox).not.toHaveBeenCalled();
      expect(d.moveToApplicationsFolder).not.toHaveBeenCalled();
    }
  });

  it("prompts on packaged macOS outside Applications and moves when confirmed", async () => {
    const d = deps();
    expect(await promptMoveToApplicationsIfNeeded(d)).toBe(true);
    expect(d.showMessageBox).toHaveBeenCalledWith({
      type: "question",
      message: "Move Atlas to the Applications folder?",
      detail:
        "Atlas cannot install updates from its current location. It will reopen after moving.",
      buttons: ["Move to Applications", "Not Now"],
      defaultId: 0,
      cancelId: 1,
    });
    expect(d.moveToApplicationsFolder).toHaveBeenCalledOnce();
    expect(d.showErrorBox).not.toHaveBeenCalled();
  });

  it("continues startup without moving when the user chooses Not Now", async () => {
    const d = deps({ showMessageBox: vi.fn(async () => ({ response: 1 })) });
    expect(await promptMoveToApplicationsIfNeeded(d)).toBe(false);
    expect(d.moveToApplicationsFolder).not.toHaveBeenCalled();
    expect(d.showErrorBox).not.toHaveBeenCalled();
  });

  it("shows an error dialog and returns false when moving returns false", async () => {
    const d = deps({ moveToApplicationsFolder: vi.fn(() => false) });
    expect(await promptMoveToApplicationsIfNeeded(d)).toBe(false);
    expect(d.showErrorBox).toHaveBeenCalledWith(
      "Couldn't Move Atlas",
      "Move Atlas to the Applications folder manually, then reopen Atlas.",
    );
  });

  it("shows an error dialog and returns false when moving throws", async () => {
    const d = deps({
      moveToApplicationsFolder: vi.fn(() => {
        throw new Error("EACCES");
      }),
    });
    expect(await promptMoveToApplicationsIfNeeded(d)).toBe(false);
    expect(d.showErrorBox).toHaveBeenCalledWith(
      "Couldn't Move Atlas",
      "Move Atlas to the Applications folder manually, then reopen Atlas.",
    );
  });
});

describe("needsMoveToApplications", () => {
  it("is false off macOS, when unpackaged, on verify runs, or with ATLAS_HOME override", () => {
    expect(needsMoveToApplications(deps({ platform: "linux" }))).toBe(false);
    expect(needsMoveToApplications(deps({ platform: "win32" }))).toBe(false);
    expect(needsMoveToApplications(deps({ isPackaged: false }))).toBe(false);
    expect(needsMoveToApplications(deps({ isVerifyRun: true }))).toBe(false);
    expect(needsMoveToApplications(deps({ atlasHomeOverride: true }))).toBe(false);
  });

  it("is true when packaged on macOS outside Applications", () => {
    expect(needsMoveToApplications(deps({ isInApplicationsFolder: () => false }))).toBe(true);
  });

  it("is true when in Applications folder check passes but volume is read-only", () => {
    expect(
      needsMoveToApplications(
        deps({ isInApplicationsFolder: () => true, isOnReadOnlyVolume: () => true }),
      ),
    ).toBe(true);
  });

  it("is false when packaged on macOS inside Applications on a writable volume", () => {
    expect(
      needsMoveToApplications(
        deps({ isInApplicationsFolder: () => true, isOnReadOnlyVolume: () => false }),
      ),
    ).toBe(false);
  });

  it("detects EROFS in isOnReadOnlyVolume without flagging EACCES or writable paths", () => {
    expect(isOnReadOnlyVolume("/Applications/Atlas.app", () => undefined)).toBe(false);
    expect(
      isOnReadOnlyVolume("/Volumes/Atlas/Atlas.app", () => {
        const error: NodeJS.ErrnoException = new Error("read-only file system");
        error.code = "EROFS";
        throw error;
      }),
    ).toBe(true);
    expect(
      isOnReadOnlyVolume("/Applications/Atlas.app", () => {
        const error: NodeJS.ErrnoException = new Error("permission denied");
        error.code = "EACCES";
        throw error;
      }),
    ).toBe(false);
  });
});

describe("moveToApplications", () => {
  it("returns null when Electron starts moving the app", () => {
    const d = deps();
    expect(moveToApplications(d)).toBeNull();
    expect(d.moveToApplicationsFolder).toHaveBeenCalledOnce();
  });

  it("returns a clear error message when moving returns false or throws", () => {
    expect(moveToApplications(deps({ moveToApplicationsFolder: () => false }))).toContain(
      "Move Atlas to the Applications folder manually",
    );
    expect(
      moveToApplications(
        deps({
          moveToApplicationsFolder: () => {
            throw new Error("cancelled");
          },
        }),
      ),
    ).toContain("Move Atlas to the Applications folder manually");
  });

  it("refuses off packaged macOS", () => {
    expect(moveToApplications(deps({ platform: "linux" }))).toContain(
      "Move Atlas to the Applications folder manually",
    );
    expect(moveToApplications(deps({ isPackaged: false }))).toContain(
      "Move Atlas to the Applications folder manually",
    );
  });
});
