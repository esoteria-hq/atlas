// Filter 1, on the Mac with no AI (.scratch/llm-wiki/spec.md, Reading the Mac): what Atlas may see
// of the rep's files. Only the folders switched on; only the kinds it reads; nothing hidden, or inside a
// hidden folder, an app or a code folder (one holding .git, or named node_modules, dist and the
// like), nor where keys and sign-ins are kept (`isSecret`, off-limits.ts). A listing also leaves out what is over the size and pages the engine asks for (files.ts).
// A file's folder is where it really is, so Desktop and Documents kept in iCloud Drive still go by
// their own switches.
import { lstat, realpath } from "node:fs/promises";
import { basename, extname, join } from "node:path";
import { MAC_FOLDERS, type MacFolder } from "../../preload/bridge";
import { FOLDER_PATHS } from "./folders";
import { isSecret } from "./off-limits";

export const KINDS_READ = new Set([
  ".pdf",
  ".docx",
  ".pptx",
  ".xlsx",
  ".xls",
  ".csv",
  ".txt",
  ".md",
]);
const CODE_FOLDER_NAMES = new Set([
  "node_modules",
  ".venv",
  "venv",
  "__pycache__",
  "dist",
  "build",
  "target",
]);

/** A file Atlas reads, by its name: one of the kinds it reads, and not hidden. Office's own lock files
 * (`~$Deck.pptx`) count as hidden: Office hides them in Finder. */
export function isReadable(name: string): boolean {
  return (
    KINDS_READ.has(extname(name).toLowerCase()) && !name.startsWith(".") && !name.startsWith("~$")
  );
}

/** Where a file is for Atlas: in reach, with its folder and its path as the rep sees it (`~/…`);
 * in a folder switched off; or somewhere Atlas never looks. */
export type Place =
  | { kind: "in_reach"; folder: MacFolder; path: string }
  | { kind: "switched_off"; folder: MacFolder }
  | { kind: "out_of_reach" };

interface Root {
  folder: MacFolder;
  /** As the rep sees it: `~/Desktop`. */
  tilde: string;
  real: string;
}

/** The folders as they are at one ask: which are on, where each really is, and which folders in
 * them Atlas skips (worked out once a folder). */
export class Reach {
  private readonly skips = new Map<string, Promise<boolean>>();

  private constructor(
    private readonly roots: Root[],
    private readonly on: ReadonlySet<MacFolder>,
    private readonly excluded: readonly string[],
  ) {}

  static async of(
    home: string,
    on: readonly MacFolder[],
    excluded: readonly string[] = [],
  ): Promise<Reach> {
    const roots: Root[] = [];
    for (const folder of MAC_FOLDERS) {
      try {
        const real = await realpath(join(home, FOLDER_PATHS[folder]));
        roots.push({ folder, tilde: `~/${FOLDER_PATHS[folder]}`, real });
      } catch {
        // Not on this Mac.
      }
    }
    const outside = await Promise.all(excluded.map((path) => realpath(path).catch(() => path)));
    return new Reach(roots, new Set(on), outside);
  }

  /** Where the folders switched on really are, for Spotlight. */
  foldersOn(): string[] {
    return this.roots.filter((root) => this.on.has(root.folder)).map((root) => root.real);
  }

  /** Where the file at `real` (its real path) is for Atlas. */
  async place(real: string): Promise<Place> {
    if (this.excluded.some((path) => real === path || real.startsWith(`${path}/`)))
      return { kind: "out_of_reach" };
    const root = this.rootOf(real);
    if (!root || real === root.real) return { kind: "out_of_reach" };
    if (!this.on.has(root.folder)) return { kind: "switched_off", folder: root.folder };
    const below = real.slice(root.real.length + 1).split("/");
    if (basename(real).startsWith(".") || isSecret(real)) return { kind: "out_of_reach" };
    let folder = root.real;
    for (const name of ["", ...below.slice(0, -1)]) {
      folder = name ? join(folder, name) : folder;
      if (await this.skipped(folder)) return { kind: "out_of_reach" };
    }
    return { kind: "in_reach", folder: root.folder, path: `${root.tilde}/${below.join("/")}` };
  }

  /** The folder the path is really in: the deepest, as Desktop kept in iCloud Drive is in it. */
  private rootOf(real: string): Root | undefined {
    return this.roots
      .filter((root) => real === root.real || real.startsWith(`${root.real}/`))
      .sort((a, b) => b.real.length - a.real.length)[0];
  }

  private skipped(folder: string): Promise<boolean> {
    let skipped = this.skips.get(folder);
    if (!skipped) {
      const name = basename(folder);
      skipped =
        name.startsWith(".") || name.toLowerCase().endsWith(".app") || CODE_FOLDER_NAMES.has(name)
          ? Promise.resolve(true)
          : holdsGit(folder);
      this.skips.set(folder, skipped);
    }
    return skipped;
  }
}

async function holdsGit(folder: string): Promise<boolean> {
  try {
    await lstat(join(folder, ".git"));
    return true;
  } catch {
    return false;
  }
}
