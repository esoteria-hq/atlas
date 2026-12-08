import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { readThisDevice, writeThisDevice } from "../../src/main/device/this-device";

describe("this-device connector persistence", () => {
  it("preserves mac_contacts and apple_mail across desktop restarts", () => {
    const dir = mkdtempSync(join(tmpdir(), "atlas-device-"));
    try {
      const path = join(dir, "device.json");
      writeThisDevice(
        {
          deviceId: "dev-1",
          connectors: ["mac_files", "mac_contacts", "apple_mail", "apple_notes"],
          foldersOff: [],
          macRoute: false,
          glancesDefaulted: true,
        },
        path,
      );

      const reloaded = readThisDevice(path, () => "unused", "darwin");
      expect(reloaded.connectors).toEqual([
        "mac_files",
        "mac_contacts",
        "apple_mail",
        "apple_notes",
      ]);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
});
