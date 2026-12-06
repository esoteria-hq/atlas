// The floor of a coding job on Linux: its coding agent runs inside bubblewrap, which shows it the
// system read-only and its home folder empty, then binds back only what the job needs
// (docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md). bubblewrap can't hide a
// file by its name wherever it is, as the Mac's box does (`box.ts`), so the home folder is hidden
// whole rather than read but for its secrets, and with a stand-in HOME (a verify run's `--files`)
// the account's own home is hidden too. What bubblewrap does with these arguments is proven on
// Linux by tests/main/coding-jobs-linux-box-real.test.ts.
import { readdirSync, realpathSync, renameSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path/posix";
import type { MacCodingAgent } from "../../contract/generated";
import { offLimitsOn, offLimitsRoots, SECRETS } from "../mac-files/off-limits";
import { type JobBoxPlaces, type ProjectGit, REPOSITORY, STATE } from "./box";
import { type Bubblewrap, bubblewrap, realBubblewrap } from "./bubblewrap";
import type { JobBox } from "./job-box";
import { socketFilter } from "./socket-filter";

export interface LinuxBoxPlaces extends Omit<JobBoxPlaces, "temp"> {
  /** The PATH the job's commands get. */
  path: string | undefined;
}

/** What the box needs to know of the computer as it is made. */
export interface Look {
  /** Where a path really is and whether it is a folder; null when nothing is there. */
  found(path: string): { real: string; folder: boolean } | null;
  /** The names in a folder. */
  names(folder: string): string[];
}

export interface LinuxComputer extends Pick<
  LinuxBoxPlaces,
  "home" | "accountHome" | "atlasFolders" | "programs"
> {
  /** Where the app keeps the box's seccomp filter (`socketFilter`), in a folder the box hides. */
  filter: string;
  /** The processor, as Node's `process.arch` names it. */
  arch: string;
}

/** A Linux computer's box for coding jobs: bubblewrap's, or the refusal saying why there is none.
 * Killing bubblewrap ends every process the job started in its box, whatever left its process
 * group, as the box's processes live in a pid namespace of its own. bubblewrap reads the seccomp
 * filter from a file descriptor, which a shell opens on the app's file as it starts bubblewrap:
 * so every way the app spawns a boxed command (`jobs.ts`) passes it, and bubblewrap closes it
 * before the job's command runs. */
export function linuxJobBox(
  computer: LinuxComputer,
  ready: () => Bubblewrap = bubblewrap(realBubblewrap),
  look: Look = realLook,
): JobBox {
  const { filter, arch, ...fixed } = computer;
  return {
    around: ({ folder, agent, temp, project, path }) => {
      const program = socketFilter(arch);
      if (!program) {
        return {
          refused:
            "Coding jobs on Linux run only on x86-64 and ARM64 computers, where Atlas can keep a job from reaching other programs through local sockets, so the job didn't start.",
        };
      }
      const found = ready();
      if ("refused" in found) return found;
      keep(filter, program);
      const places = { ...fixed, folder, agent, ownTemp: temp, project, path };
      return {
        program: "/bin/sh",
        args: [
          "-c",
          'filter=$1; shift; exec "$@" 3<"$filter"',
          "sh",
          filter,
          found.bwrap,
          "--seccomp",
          "3",
          ...linuxBoxArgs(places, look),
        ],
      };
    },
    holdsAll: true,
  };
}

/** Writes `content` to `file` whole, or not at all. */
function keep(file: string, content: Buffer): void {
  const next = `${file}.${process.pid}.new`;
  writeFileSync(next, content, { mode: 0o600 });
  renameSync(next, file);
}

/** The computer as it is. */
export const realLook: Look = {
  found: (path) => {
    try {
      const real = realpathSync(path);
      return { real, folder: statSync(real).isDirectory() };
    } catch {
      return null;
    }
  },
  names: (folder) => {
    try {
      return readdirSync(folder);
    } catch {
      return [];
    }
  },
};

/** What the box shows at a place: an empty, throwaway folder, writable or not (`sealed`); an empty
 * file that keeps nothing written to it and can't be replaced or removed (`nothing`, /dev/null:
 * bubblewrap's other binds refuse opening a device); or what is at `from`, read-only or writable.
 * A later mount at a place or above it hides an earlier one. */
type Mount =
  | { at: string; show: "empty" }
  | { at: string; show: "sealed" }
  | { at: string; show: "nothing" }
  | { at: string; show: "read" | "write"; from: string };

/** The system's places where other programs keep their sockets, temporary files and the drives
 * the user mounted: /run holds the user's session (an SSH or GPG agent's socket, D-Bus, rootless
 * Docker and Podman) and /run/docker.sock. */
const HIDDEN = ["/tmp", "/var/tmp", "/run", "/media", "/mnt"];
/** Where systemd-resolved, which Ubuntu's /etc/resolv.conf leads to, takes the name lookups. */
const RESOLVER = "/run/systemd/resolve";

/** Where the common language and version managers keep the tools they install, each bound back
 * read-only when it is there, never the folder it is in (`~/.local` holds the keyrings). */
const MANAGERS = [
  ".nvm",
  ".pyenv",
  ".rustup",
  ".cargo/bin",
  "go/bin",
  ".bun/bin",
  ".deno",
  ".volta",
  ".asdf",
  ".local/share/mise",
  // pnpm's global programs, which are on the user's PATH, and the pnpm versions it runs for a
  // project that names one.
  ".local/share/pnpm",
  ".sdkman",
  "miniconda3",
  "anaconda3",
  ".nix-profile",
];
/** Where build tools keep their caches, bound back writable when there: Linux's counterparts of
 * the Mac's own state (`box.ts`, `OWN_STATE`). */
const CACHES = [
  ".cache",
  ".npm",
  ".bun/install/cache",
  ".yarn/berry/cache",
  ".local/share/pnpm/store",
  ".cargo/registry",
  ".cargo/git",
  "go/pkg/mod",
  ".gradle/caches",
  ".m2/repository",
];
/** The user's own coding agent's state, its sign-in among it, bound back writable for that agent
 * alone: Atlas's coding agent keeps its state in the job's folder and reads none of the user's
 * personal skills (`~/.claude/skills`). */
const AGENTS_OWN: Record<MacCodingAgent, { folders: string[]; files: RegExp | null }> = {
  atlas: { folders: [], files: null },
  claude_code: {
    folders: [".claude", ".local/state/claude", ".local/share/claude"],
    files: /^\.claude\.json/,
  },
  codex: { folders: [".codex"], files: null },
};
/** Where Linux keeps passwords and sign-ins the shared list (`off-limits.ts`) names only by their
 * Mac places: the desktop's keyrings, browsers' profiles, password managers, and NSS's
 * certificates and keys. All are in the hidden home folder; these keep a tool or cache folder
 * bound back from bringing one into the box. */
const LINUX_SECRETS = [
  ".local/share/keyrings",
  ".mozilla",
  ".config/google-chrome",
  ".config/chromium",
  ".config/BraveSoftware",
  ".config/microsoft-edge",
  ".config/1Password",
  ".config/Bitwarden",
  ".pki",
];

/** bubblewrap's arguments for a job's box, before the program it runs: everything after `--` is
 * the program and its own arguments. */
export function linuxBoxArgs(places: LinuxBoxPlaces, look: Look): string[] {
  const { folder } = places;
  const mounts: Mount[] = [
    ...HIDDEN.filter((place) => look.found(place)?.folder).map(empty),
    ...resolver(look).map((place) => read(place)),
    ...homesOf(places).map(empty),
    ...usersOwn(places, look),
    ...places.programs.filter((place) => look.found(place)).map((place) => read(place)),
    read(folder),
    write(join(folder, REPOSITORY)),
    write(join(folder, STATE)),
    ...(places.project ? projectGit(places.project, look) : []),
    write(places.ownTemp),
  ];
  return [
    "--ro-bind",
    "/",
    "/",
    "--dev",
    "/dev",
    "--proc",
    "/proc",
    ...mounts.flatMap(argsOf),
    "--unshare-pid",
    "--unshare-ipc",
    "--new-session",
    "--die-with-parent",
    "--cap-drop",
    "ALL",
    "--",
  ];
}

/** HOME and the account's own home, the outer first: one folder unless HOME is a stand-in. */
function homesOf({ home, accountHome }: LinuxBoxPlaces): string[] {
  return [...new Set([home, accountHome])].sort();
}

/** What of the user's home folders the job gets back: their tools read-only (the PATH's folders in
 * either, the language managers'), and their build tools' caches and their own coding agent's
 * state writable from HOME alone, where the job's tools write them; never a folder that is or
 * holds an off-limits place, and with every secret place just inside one it binds hidden again.
 * A folder inside another is bound after it. */
function usersOwn(places: LinuxBoxPlaces, look: Look): Mount[] {
  const { home } = places;
  const homes = homesOf(places);
  // Each home's off-limits places, not everything outside a stand-in HOME as `offLimitsOn` has
  // it: the user's tools in the account's own home are bound back too.
  const offLimitsAt = homes.map((each) => offLimitsOn(each, places.atlasFolders, each));
  const roots = [
    ...offLimitsRoots(home, places.accountHome, places.atlasFolders),
    ...homes.flatMap((each) => LINUX_SECRETS.map((place) => join(each, place))),
  ];
  const bindable = (real: string) =>
    !homes.some((each) => within(real, each)) &&
    !offLimitsAt.some((offLimits) => offLimits(real)) &&
    !isLinuxSecret(real) &&
    !roots.some((root) => root !== real && within(real, root) && look.found(root));
  const fromPath = (places.path ?? "")
    .split(":")
    .filter((place) => place.startsWith("/") && homes.some((each) => within(each, place)));
  const own = AGENTS_OWN[places.agent];
  const wanted: { at: string; show: "read" | "write" }[] = [
    ...fromPath.map((at) => ({ at, show: "read" as const })),
    ...homes.flatMap((each) =>
      MANAGERS.map((place) => ({ at: join(each, place), show: "read" as const })),
    ),
    ...[...CACHES, ...own.folders].map((place) => ({
      at: join(home, place),
      show: "write" as const,
    })),
    ...look
      .names(home)
      .filter((name) => own.files?.test(name))
      .map((name) => ({ at: join(home, name), show: "write" as const })),
  ];
  const binds = new Map<string, Mount>();
  const covers: Mount[] = [];
  for (const { at, show } of wanted) {
    const found = look.found(at);
    if (!found || !bindable(found.real) || binds.has(at)) continue;
    for (const place of new Set([found.real, at])) {
      binds.set(place, { at: place, show, from: found.real });
    }
    if (!found.folder) continue;
    for (const secret of [...SECRETS, ...LINUX_SECRETS]) {
      const place = join(found.real, secret);
      const inside = look.found(place);
      if (inside) covers.push(inside.folder ? empty(place) : nothing(place));
    }
  }
  const sorted = [...binds.values()].sort((one, other) => (one.at < other.at ? -1 : 1));
  return [...sorted, ...covers];
}

/** What a job in a side copy of a Project folder sees of the project's git folder (C), whose
 * checkout stays hidden with the home folder. C is a throwaway folder with each thing in it bound
 * back: `objects`, `refs` and `logs` writable, so a commit, a branch, a stash, a tag, a rebase or
 * a fetch works, but for the user's checkout's own reflog (`logs/HEAD`), which git outside
 * appends to as the user switches branches, read-only; the rest read-only, the other worktrees'
 * folders among them; and the side copy's own folder writable but for the files naming where it
 * and C are. Whatever git makes in C itself
 * (a ref deletion's `packed-refs.lock`, `gc.pid`) is made in the throwaway folder and gone with
 * the box, so nothing git outside the box would follow (a `commondir`, `config.worktree`,
 * `modules/`) reaches the project. Rewriting `packed-refs` fails, as replacing a file bound in
 * fails, and so does making one or a `shallow` where there is none (git would otherwise lose the
 * refs it packs, or keep objects whose parents it lacks): deleting a branch or tag with `git
 * branch -D` or `git tag -d`, `git pack-refs` and `git gc` fail in the box. `objects/info` is
 * read-only (other places to read objects from, `alternates`), which fails `git commit-graph
 * write`. git's measured runs are in the ADR. */
function projectGit({ common, admin, held }: ProjectGit, look: Look): Mount[] {
  const writable = new Set(["objects", "refs", "logs"]);
  const info = join(common, "objects", "info");
  const own = admin && look.found(admin) ? admin : null;
  return [
    empty(common),
    ...look
      .names(common)
      .sort()
      .map((name) => {
        const place = join(common, name);
        return writable.has(name) ? write(place) : read(place);
      }),
    ...["packed-refs", "shallow"]
      .map((name) => join(common, name))
      .filter((place) => !look.found(place))
      .map(nothing),
    look.found(info) ? read(info) : { at: info, show: "sealed" },
    ...heldFile(join(common, "logs", "HEAD"), look),
    ...heldFolders(common, held, look),
    ...held.flatMap((branch) => heldBranch(common, branch, look)),
    ...(own ? sideCopysOwn(own, look) : []),
  ];
}

/** A branch another worktree has checked out, which the job's git reads but can't move or delete:
 * its loose ref and reflog bound read-only, so replacing the ref or appending to its log fails;
 * or, where the branch is packed alone, an empty, unwritable folder where its loose ref would be
 * made, which git reads past to the packed one and can't remove. bubblewrap leaves that folder in
 * the project's `refs` once the box is gone, and git outside reads past it as well and removes it
 * at the branch's next update; an empty file there instead would break the branch. */
function heldBranch(common: string, branch: string, look: Look): Mount[] {
  const heads = join(common, "refs", "heads");
  const ref = join(heads, branch);
  const loose = look.found(ref);
  const log = heldFile(join(common, "logs", "refs", "heads", branch), look);
  if (loose && !loose.folder) return [read(ref), ...log];
  // Sealed at the first folder on the way that isn't there, which bubblewrap would otherwise
  // make, unpinned (`heldFolders`), as it makes the sealed folder.
  const steps = branch.split("/");
  const missing = steps
    .map((_, at) => join(heads, ...steps.slice(0, at + 1)))
    .find((place) => !look.found(place));
  return [{ at: missing ?? ref, show: "sealed" }, ...log];
}

/** `refs/heads`, `logs/refs` and every folder from them down to a branch another worktree has
 * checked out, each bound onto itself where it is there: a folder a mount is on can't be renamed,
 * so the job can't move one aside with the branch's held ref or reflog in it and make it again
 * without them. */
function heldFolders(common: string, held: string[], look: Look): Mount[] {
  if (held.length === 0) return [];
  const heads = join(common, "refs", "heads");
  const logs = join(common, "logs", "refs");
  const places = new Set([heads, logs, join(logs, "heads")]);
  for (const branch of held) {
    const steps = branch.split("/").slice(0, -1);
    steps.forEach((_, at) => {
      for (const top of [heads, join(logs, "heads")])
        places.add(join(top, ...steps.slice(0, at + 1)));
    });
  }
  return [...places]
    .filter((place) => {
      const found = look.found(place);
      return found?.folder && found.real === place;
    })
    .sort()
    .map((place) => write(place));
}

/** A file bound read-only onto itself, so it can't be replaced (by a link git outside the box
 * would append through) or written; none when it isn't a plain file there. */
function heldFile(place: string, look: Look): Mount[] {
  const found = look.found(place);
  return found && !found.folder && found.real === place ? [read(place)] : [];
}

/** The side copy's own folder in the project's git folder, writable but for the files naming
 * where it and the git folder are, which `git worktree prune` outside the box trusts to say what
 * to delete, and its own settings, which git reads only for it. An empty, unwritable stand-in is
 * made in the folder for those settings when it has none; never for the other two, as git takes
 * an empty `gitdir` for a side copy to prune. */
function sideCopysOwn(admin: string, look: Look): Mount[] {
  const settings = join(admin, "config.worktree");
  return [
    write(admin),
    ...["gitdir", "commondir"]
      .map((name) => join(admin, name))
      .filter((place) => look.found(place))
      .map((place) => read(place)),
    look.found(settings) ? read(settings) : nothing(settings),
  ];
}

/** Whether a path is in one of Linux's secret places (`LINUX_SECRETS`) at any depth. */
function isLinuxSecret(path: string): boolean {
  const names = path.split("/");
  return LINUX_SECRETS.some((place) => {
    const steps = place.split("/");
    return names.some((_, at) => steps.every((step, next) => names[at + next] === step));
  });
}

/** Whether `path` is `folder` or in it. */
function within(folder: string, path: string): boolean {
  return path === folder || path.startsWith(folder === "/" ? "/" : `${folder}/`);
}

/** The folders in /run the name lookups need: systemd-resolved's, and wherever
 * /etc/resolv.conf really is when that is in /run (NetworkManager's on some systems). */
function resolver(look: Look): string[] {
  const conf = look.found("/etc/resolv.conf")?.real;
  const confFolder = conf?.startsWith("/run/") ? conf.slice(0, conf.lastIndexOf("/")) : null;
  const places = [
    ...(look.found(RESOLVER)?.folder ? [RESOLVER] : []),
    ...(confFolder ? [confFolder] : []),
  ];
  return [...new Set(places)];
}

function empty(at: string): Mount {
  return { at, show: "empty" };
}

function read(from: string, at = from): Mount {
  return { at, show: "read", from };
}

function write(from: string, at = from): Mount {
  return { at, show: "write", from };
}

function nothing(at: string): Mount {
  return { at, show: "nothing" };
}

function argsOf(mount: Mount): string[] {
  if (mount.show === "empty") return ["--tmpfs", mount.at];
  if (mount.show === "nothing") return ["--dev-bind", "/dev/null", mount.at];
  if (mount.show === "sealed") return ["--tmpfs", mount.at, "--remount-ro", mount.at];
  return [mount.show === "read" ? "--ro-bind" : "--bind", mount.from, mount.at];
}
