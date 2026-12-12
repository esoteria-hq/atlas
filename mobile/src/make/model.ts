import type {
  ArtifactView,
  CodingJobCard,
} from "../../../desktop/src/contract/generated";
export interface MakeKind {
  id: string;
  word: string;
  coming?: boolean;
}
export type Ratio = "1:1" | "4:3" | "3:4" | "16:9" | "9:16";
// The desktop table is pure at runtime. Its IconName type pulls the desktop-only SVG renderer into tsconfig.
export const {
  RATIOS,
  DEFAULT_RATIO,
  TOOL_SKILL,
  kindsFor,
  askOf,
  kindById,
}: {
  RATIOS: readonly Ratio[];
  DEFAULT_RATIO: Ratio;
  TOOL_SKILL: string;
  kindsFor: (
    served: null,
    pictures: boolean,
    tools: boolean,
  ) => readonly MakeKind[];
  askOf: (kind: MakeKind, text: string, ratio: Ratio) => string;
  kindById: (id: string) => MakeKind;
} = require("../../../desktop/src/renderer/app/make/kinds");
export function requestWords(id: string, text: string, ratio: Ratio) {
  return askOf(kindById(id), text, ratio);
}
type Job = Pick<CodingJobCard, "project" | "started_at"> & {
  artifacts?: { file_id?: string | null }[];
};
export function projects<T extends Job>(jobs: T[]) {
  const groups = new Map<string, T[]>();
  for (const job of [...jobs].sort((a, b) => b.started_at - a.started_at)) {
    const name = job.project.trim();
    if (!name) continue;
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name)?.push(job);
  }
  return [...groups].map(([name, changes]) => ({ name, changes }));
}
type File = Pick<
  ArtifactView,
  | "name"
  | "kind"
  | "id"
  | "session_id"
  | "created_at"
  | "storyboard"
  | "version_of"
  | "root_session_id"
>;
export const owner = (file: File) => file.root_session_id ?? file.session_id;
function kindOf(file: File) {
  switch (file.kind) {
    case "image":
      return "picture";
    case "video":
      return "video";
    case "canvas":
      return "canvas";
    case "office":
      if (/\.(pptx?|key|odp)$/i.test(file.name)) return "deck";
      if (/\.(xlsx?|xlsm|csv|ods|numbers)$/i.test(file.name)) return "sheet";
      return "document";
    case "pdf":
    case "doc":
      return "document";
    default:
      return null;
  }
}
export function gallery<T extends File>(files: T[], jobs: Job[]) {
  const used = new Set(
    jobs
      .filter((j) => j.project.trim())
      .flatMap((j) => j.artifacts?.map((a) => a.file_id) ?? []),
  );
  const pieces = new Map<
    string,
    { kind: NonNullable<ReturnType<typeof kindOf>>; versions: T[] }
  >();
  for (const file of [...files].sort((a, b) => b.created_at - a.created_at)) {
    const kind = kindOf(file);
    if (!kind || file.storyboard || used.has(file.id)) continue;
    const id = file.version_of
      ? "of:" + file.version_of
      : owner(file) + "/" + file.name;
    if (!pieces.has(id)) pieces.set(id, { kind, versions: [] });
    pieces.get(id)?.versions.push(file);
  }
  return [...pieces].map(([id, piece]) => ({
    id,
    ...piece,
    latest: piece.versions[0],
  }));
}
