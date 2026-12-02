// Compare the downloaded payload's embedded release identity before handing it to an installer.
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { isRecord, readJson } from "../shared/narrow";
import type { DesktopTarget } from "./updater";

const execute = promisify(execFile);

/** Mac ZIP identity is a signed bundle resource; Windows identity is a signed NSIS version resource. */
export async function verifyPackageIdentity(
  platform: string,
  path: string,
  target: DesktopTarget,
): Promise<void> {
  if (platform === "darwin") {
    const { stdout } = await execute(
      "/usr/bin/unzip",
      ["-p", path, "Atlas.app/Contents/Resources/atlas-release.json"],
      { encoding: "utf8", timeout: 10_000, maxBuffer: 64 * 1024 },
    );
    const identity = readJson(stdout);
    if (
      isRecord(identity) &&
      identity["version"] === target.version &&
      identity["commit"] === target.commit
    )
      return;
  } else {
    const script =
      "[Console]::OutputEncoding = [Text.Encoding]::UTF8; [Diagnostics.FileVersionInfo]::GetVersionInfo($env:ATLAS_UPDATE_PACKAGE).Comments";
    const { stdout } = await execute(
      "powershell.exe",
      [
        "-NoProfile",
        "-NonInteractive",
        "-EncodedCommand",
        Buffer.from(script, "utf16le").toString("base64"),
      ],
      {
        encoding: "utf8",
        env: { ...process.env, ATLAS_UPDATE_PACKAGE: path },
        timeout: 10_000,
        maxBuffer: 64 * 1024,
      },
    );
    if (stdout.trim() === `Atlas:${target.version}:${target.commit}`) return;
  }
  throw new Error(
    "The downloaded package identity differs from the checked release. Check for updates again.",
  );
}
