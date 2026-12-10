// The files published for a session, as its replies' file cards show them.
import { useQuery } from "@tanstack/react-query";
import type { DriveFileView } from "../../contract/generated";
import type { OpenFile } from "./files";
import { sessionFileOf, useFilesApi } from "./published-files";

export { sessionFileOf };

export interface SessionFile {
  id: string;
  name: string;
  kind: OpenFile["kind"];
  bytes: number;
  mediaType: string;
  /** Where on the cloud computer it was published from, in the one spelling MEDIA: paths take
   * (`lib/cloud-path.ts`). */
  sourcePath: string | null;
  /** The stored reply it was made in (`s<id>`), when known. */
  replyId: string | null;
  /** When Atlas made it (seconds since the epoch). */
  madeAt: number;
  /** Its Drive file, the user's own in their Atlas folder, when it was placed as one. */
  driveFile: DriveFileView | null;
  /** Atlas last found its Drive file removed from the user's drive: the card says so. */
  driveRemoved: boolean;
  /** Why it isn't finished: a check failed, or one that applies couldn't run. Null when every
   * check passed or it has none. */
  unfinished: "failed" | "not_run" | null;
  /** A deck's storyboard: its plan for the user to approve, never the deck. Its card says so, and
   * Documents and What Atlas did never list it. */
  plan: boolean;
}

/** A session's published files, and the folders old Projects moved to at the home folder's top
 * (`inHomeFolder`). */
export interface SessionFiles {
  files: SessionFile[];
  homeProjects: ReadonlySet<string>;
}

/** The answer a file card stands in, which picks the version of a path the card shows: Atlas
 * publishes a path again each time it sends the file anew (a deck's storyboard, then the deck). */
export interface CardsAnswer {
  /** The file was made in this answer. */
  made(file: SessionFile): boolean;
  /** The file was made before this answer; every file is, for an answer not stored yet. */
  before(file: SessionFile): boolean;
  /** The answer is going now, so a path it names may be a version published since the session's
   * files were read. */
  going: boolean;
}

/** The published file a MEDIA: path or a sent file names: the one with that id, or the version
 * published from that path that `answer` sent, or else that version of the one file in the same
 * folder named so but for case and separators (spaces, `_`, `-`, `.`), as when Atlas retypes
 * `ABM_Checkpoint.xlsx` as `ABMCheckpoint.xlsx`. None when no file, or more than one, fits.
 * `files` are newest first, as the engine lists them. */
export function namedFile(
  files: SessionFile[],
  path: string,
  answer: CardsAnswer | null = null,
): SessionFile | undefined {
  const byId = files.find((f) => f.id === path);
  if (byId) return byId;
  const versions = files.filter((f) => f.sourcePath === path);
  if (versions.length > 0) return versionFor(versions, answer);
  const loose = looseName(path);
  const close = files.filter((f) => f.sourcePath !== null && looseName(f.sourcePath) === loose);
  return new Set(close.map((f) => f.sourcePath)).size === 1 ? versionFor(close, answer) : undefined;
}

const versionFor = (versions: SessionFile[], answer: CardsAnswer | null) =>
  (answer && (versions.find(answer.made) ?? versions.find(answer.before))) ?? versions[0];

function looseName(path: string): string {
  const cut = path.lastIndexOf("/") + 1;
  const name = path.slice(cut);
  const dot = name.lastIndexOf(".");
  const stem = dot > 0 ? name.slice(0, dot) : name;
  const extension = dot > 0 ? name.slice(dot).toLowerCase() : "";
  return path.slice(0, cut) + stem.toLowerCase().replace(/[\s_.-]+/g, "") + extension;
}

export const sessionFilesKey = (sessionId: string | null) => ["session-files", sessionId];

export function useSessionFiles(sessionId: string | null) {
  return useSessionFilesQuery(sessionId, (read) => read.files);
}

/** The old Projects' moved folders' names, from the same read as the session's files. */
export function useHomeProjects(sessionId: string | null): ReadonlySet<string> {
  return useSessionFilesQuery(sessionId, (read) => read.homeProjects).data ?? NO_PROJECTS;
}

const NO_PROJECTS: ReadonlySet<string> = new Set();

function useSessionFilesQuery<T>(sessionId: string | null, select: (read: SessionFiles) => T) {
  const files = useFilesApi();
  return useQuery({
    queryKey: sessionFilesKey(sessionId),
    queryFn: () => files.sessionFiles(sessionId ?? ""),
    enabled: sessionId !== null,
    select,
  });
}
