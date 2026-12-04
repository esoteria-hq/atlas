// Compare the downloaded payload's embedded release identity before handing it to an installer.
import { execFile } from "node:child_process";
import { chmod, mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { promisify } from "node:util";
import { isRecord, readJson } from "../shared/narrow";
import type { DesktopTarget } from "./updater";

const execute = promisify(execFile);

/** Mac ZIP identity is a signed bundle resource; Windows identity is a signed NSIS version resource;
 * a Linux AppImage's is the same stamp, which its runtime's --appimage-extract takes out alone,
 * without opening the app. Linux has no code signature: electron-updater has already checked the
 * download's SHA-512 against the feed's. */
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
    if (names(identity, target)) return;
  } else if (platform === "linux") {
    if (names(await appImageStamp(path), target)) return;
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

function names(identity: unknown, target: DesktopTarget): boolean {
  return (
    isRecord(identity) &&
    identity["version"] === target.version &&
    identity["commit"] === target.commit
  );
}

/** The release stamp inside an AppImage, or null when it has none to read. */
async function appImageStamp(path: string): Promise<unknown> {
  const place = await mkdtemp(join(tmpdir(), "atlas-update-"));
  try {
    await chmod(path, 0o755);
    await execute(path, ["--appimage-extract", "resources/atlas-release.json"], {
      cwd: place,
      timeout: 30_000,
      maxBuffer: 64 * 1024,
    });
    return readJson(
      await readFile(join(place, "squashfs-root/resources/atlas-release.json"), "utf8"),
    );
  } catch {
    return null;
  } finally {
    await rm(place, { recursive: true, force: true });
  }
}
