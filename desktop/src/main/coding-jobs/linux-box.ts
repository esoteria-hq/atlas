// The floor of a coding job on Linux: its coding agent runs inside bubblewrap, which shows it the
// system read-only and its home folder empty, then binds back only what the job needs
// (docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md). bubblewrap can't hide a
// file by its name wherever it is, as the Mac's box does (`box.ts`), so the home folder is hidden
// whole rather than read but for its secrets. What bubblewrap does with these arguments is proven
// on Linux by tests/main/coding-jobs-linux-box-real.test.ts.
import { join } from "node:path/posix";
import { type JobBoxPlaces, REPOSITORY, STATE } from "./box";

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

/** What the box shows at a place: an empty, throwaway folder; or what is at `from`, read-only or
 * writable. A later mount at a place or above it hides an earlier one. */
type Mount = { at: string; show: "empty" } | { at: string; show: "read" | "write"; from: string };

/** The system's places where other programs keep their sockets, temporary files and the drives
 * the user mounted: /run holds the user's session (an SSH or GPG agent's socket, D-Bus, rootless
 * Docker and Podman) and /run/docker.sock. */
const HIDDEN = ["/tmp", "/var/tmp", "/run", "/media", "/mnt"];
/** Where systemd-resolved, which Ubuntu's /etc/resolv.conf leads to, takes the name lookups. */
const RESOLVER = "/run/systemd/resolve";

/** bubblewrap's arguments for a job's box, before the program it runs: everything after `--` is
 * the program and its own arguments. */
export function linuxBoxArgs(places: LinuxBoxPlaces, look: Look): string[] {
  const { folder, home } = places;
  const mounts: Mount[] = [
    ...HIDDEN.filter((place) => look.found(place)?.folder).map(empty),
    ...resolver(look).map((place) => read(place)),
    empty(home),
    ...places.programs.filter((place) => look.found(place)).map((place) => read(place)),
    read(folder),
    write(join(folder, REPOSITORY)),
    write(join(folder, STATE)),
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

function argsOf(mount: Mount): string[] {
  if (mount.show === "empty") return ["--tmpfs", mount.at];
  return [mount.show === "read" ? "--ro-bind" : "--bind", mount.from, mount.at];
}
