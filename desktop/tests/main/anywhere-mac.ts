// A Mac's home folder made for one test, a mounted drive, Spotlight over both, and what main does on
// the screen and in the Trash, behind Files anywhere on this Mac (anywhere.ts, changes.ts).
import {
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmSync,
  statSync,
  utimesSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { basename, dirname, join } from "node:path";
import type { DeviceAsk, DeviceMethods } from "../../src/contract/generated";
import { answerer, type DeviceMethod, DeviceRefused } from "../../src/main/device/asks";
import {
  type AnywherePorts,
  type AnywhereSpotlight,
  macFilesAnywhere,
} from "../../src/main/mac-files/anywhere";
import { macFileChanges } from "../../src/main/mac-files/changes";
import type { MacFolder } from "../../src/preload/bridge";

/** 2026-10-09 15:00 UTC, in Unix seconds. */
export const T = 1_791_558_000;
export const SEARCH = {
  words: null,
  name: null,
  kind: null,
  folder: null,
  changed_after: null,
  changed_before: null,
  limit: 20,
};

/** A Mac's home folder for one test, a mounted drive, and Spotlight over both. */
export class TestMac {
  readonly home = realpathSync(mkdtempSync(join(tmpdir(), "atlas-home-")));
  readonly volumes = realpathSync(mkdtempSync(join(tmpdir(), "atlas-volumes-")));
  /** Spotlight can't search (switched off, or the index is broken). */
  spotlightOff = false;
  /** Drives under /Volumes, by name, that Spotlight doesn't index. */
  readonly unindexed = new Set<string>();
  /** Files macOS keeps only in iCloud, by real path. */
  readonly inICloudOnly = new Set<string>();
  /** What went to the Trash, as the rep sees it. */
  readonly trashed: string[] = [];
  /** What was opened on the screen, and how. */
  readonly opened: [string, "app" | "finder"][] = [];
  /** Files asked to download from iCloud, and whether they never come. */
  readonly downloaded: string[] = [];
  stuckInICloud = false;
  /** Folders macOS keeps Atlas out of. */
  readonly refused = new Set<MacFolder>();
  vaults: string[] = [];
  /** What Spotlight was asked to search under. */
  readonly scopes: string[][] = [];
  switchedOn: "mac_files"[] = ["mac_files"];
  readonly ports: AnywherePorts = {
    home: this.home,
    accountHome: this.home,
    volumes: this.volumes,
    atlasFolders: () => [join(this.home, "Library/Application Support/Atlas")],
    vaults: () => this.vaults,
    spotlight: this.spotlight(),
    notDownloaded: async (paths) => new Set(paths.filter((p) => this.inICloudOnly.has(p))),
    download: async (real) => {
      this.downloaded.push(real);
      if (this.stuckInICloud) return false;
      this.inICloudOnly.delete(real);
      return true;
    },
    trash: async (real) => {
      this.trashed.push(this.shown(real));
      rmSync(real, { recursive: true });
    },
    open: async (real, how) => {
      this.opened.push([real, how]);
    },
    access: async (folder) => (this.refused.has(folder) ? "needs_permission" : "allowed"),
  };
  private readonly answer = answerer(() => this.switchedOn, {
    ...macFilesAnywhere(this.ports),
    ...macFileChanges(this.ports),
  });

  constructor() {
    for (const folder of ["Desktop", "Documents", "Downloads"]) {
      mkdirSync(join(this.home, folder), { recursive: true });
    }
  }

  /** `path` as the rep sees it (`~/…` or `/Volumes/…`), on this Mac. */
  at(path: string): string {
    if (path.startsWith("/Volumes/")) return join(this.volumes, path.slice("/Volumes/".length));
    return path === "~" ? this.home : join(this.home, path.slice(2));
  }

  /** A real path as the rep sees it. */
  shown(real: string): string {
    if (real.startsWith(`${this.volumes}/`))
      return `/Volumes/${real.slice(this.volumes.length + 1)}`;
    return real === this.home ? "~" : `~/${real.slice(this.home.length + 1)}`;
  }

  put(path: string, data: string, changed = T): string {
    const at = this.at(path);
    mkdirSync(dirname(at), { recursive: true });
    writeFileSync(at, data);
    utimesSync(at, changed, changed);
    return at;
  }

  async ask<M extends DeviceMethod>(
    method: M,
    params: DeviceMethods[M]["params"],
  ): Promise<DeviceMethods[M]["result"]> {
    const ask = { type: "ask", id: "1", method, params } as DeviceAsk;
    return (await this.answer(ask)) as DeviceMethods[M]["result"];
  }

  async refusal(method: DeviceMethod, params: unknown): Promise<DeviceRefused> {
    const ask = { type: "ask", id: "1", method, params } as DeviceAsk;
    try {
      await this.answer(ask);
    } catch (error) {
      if (error instanceof DeviceRefused) return error;
      throw error;
    }
    throw new Error("Expected a refusal");
  }

  /** An index of every file and folder under the scopes but drives it doesn't index, matching
   * every word in a file's words or name, case and accents aside: Spotlight's free-text search,
   * loosely. As Spotlight does, it answers in no order of date (here, by path), `~/Library`
   * included, each hit with the content-change date it last indexed. Kind, folder and time bounds
   * are left to the Mac's own look, as Spotlight's index may lag a change. */
  private spotlight(): AnywhereSpotlight {
    return {
      search: async (query, scopes) => {
        this.scopes.push([...scopes]);
        if (this.spotlightOff) return null;
        const wanted = [...said(query.words), ...said(query.name)];
        return scopes
          .flatMap(everything)
          .filter((path) => !this.onUnindexedDrive(path))
          .filter((path) => {
            const text = folded(`${basename(path)} ${contents(path)}`);
            return wanted.every((word) => text.includes(word));
          })
          .sort()
          .map((path) => ({ path, changed: statSync(path).mtimeMs / 1000 }));
      },
      indexes: async (drive) => !this.onUnindexedDrive(drive),
    };
  }

  private onUnindexedDrive(path: string): boolean {
    if (!path.startsWith(`${this.volumes}/`)) return false;
    return this.unindexed.has(path.slice(this.volumes.length + 1).split("/")[0] ?? "");
  }
}

function folded(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

function said(words: string | null): string[] {
  return folded(words ?? "")
    .split(/[^\p{L}\p{N}]+/u)
    .filter(Boolean);
}

function everything(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true, recursive: true }).map((entry) =>
    join(entry.parentPath, entry.name),
  );
}

function contents(path: string): string {
  try {
    return readFileSync(path, "utf8");
  } catch {
    return "";
  }
}
