// How Atlas's launches went on this computer, kept in ~/.atlas: the last version that started, the
// last that couldn't, and where a version's installer is published.
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { ReleaseChannel } from "../shared/client-version";
import { isRecord, isString, readJson } from "../shared/narrow";
import { atlasHome } from "./atlas-home";

/** A desktop build: its version and full commit, which its installer's name carries. */
export interface Build {
  version: string;
  commit: string;
}

export interface Startups {
  lastStarted: Build | null;
  couldNotStart: Build | null;
}

const buildOf = (value: unknown): Build | null => {
  if (!isRecord(value)) return null;
  const { version, commit } = value;
  return isString(version) && isString(commit) ? { version, commit } : null;
};

export function startups(home = atlasHome()) {
  const path = join(home, "startups.json");
  const read = (): Startups => {
    let kept: unknown;
    try {
      kept = readJson(readFileSync(path, "utf8"));
    } catch {
      kept = null;
    }
    return isRecord(kept)
      ? { lastStarted: buildOf(kept.lastStarted), couldNotStart: buildOf(kept.couldNotStart) }
      : { lastStarted: null, couldNotStart: null };
  };
  const write = (next: Startups) => {
    mkdirSync(home, { recursive: true, mode: 0o700 });
    writeFileSync(path + ".tmp", JSON.stringify(next), { mode: 0o600 });
    renameSync(path + ".tmp", path);
  };
  return {
    read,
    /** `build` started: it is the last that did, and no longer the one that couldn't. */
    started: (build: Build) => {
      const { couldNotStart } = read();
      write({
        lastStarted: build,
        couldNotStart: couldNotStart?.version === build.version ? null : couldNotStart,
      });
    },
    couldNotStart: (build: Build) => write({ ...read(), couldNotStart: build }),
  };
}

/** The feed's https base for this computer's builds, from the package's app-update.yml (what
 * electron-builder seals in from ATLAS_DESKTOP_UPDATE_URL); null when it names none. */
export function feedBase(yml: string): string | null {
  const url = /^url:\s*['"]?(https:\/\/[^'"\s]+?)\/?['"]?\s*$/m.exec(yml)?.[1];
  return url ? `${url}/` : null;
}

/** Rewrites a packaged feed URL's channel segment (`/stable/`, `/nightly/`, or legacy `/canary/`) to `channel`. */
export function channelFeedUrl(feedUrl: string, channel: ReleaseChannel): string {
  const parsed = new URL(feedUrl);
  const replaced = parsed.pathname.replace(/\/(stable|nightly|canary)(\/|$)/, `/${channel}$2`);
  parsed.pathname = replaced.endsWith("/") ? replaced : `${replaced}/`;
  return parsed.href;
}

/** The feed the package in `resources` updates from, which its installers are published beside;
 * null when it names none (an unpackaged or smoke build). */
export function packagedFeed(resources: string = process.resourcesPath): string | null {
  try {
    return feedBase(readFileSync(join(resources, "app-update.yml"), "utf8"));
  } catch {
    return null;
  }
}

/** The installer of `build` on the feed, as scripts/release-artifacts.mjs names each release's
 * and scripts/publish_desktop.py keeps it, never replaced; null without a feed. Windows's
 * installer is its update too, named without the commit; the Mac's DMG keeps it. */
export function installerLink({
  build,
  feed,
  platform,
  arch,
}: {
  build: Build;
  feed: string | null;
  platform: string;
  arch: string;
}): string | null {
  if (!feed) return null;
  const name =
    platform === "darwin"
      ? `Atlas-${build.version}-${build.commit.slice(0, 12)}-darwin-universal.dmg`
      : platform === "win32"
        ? `Atlas-${build.version}-win32-${arch}.exe`
        : platform === "linux"
          ? `Atlas-${build.version}-linux-${arch}.AppImage`
          : null;
  if (!name) return null;
  return new URL(encodeURIComponent(name), feed).href;
}
