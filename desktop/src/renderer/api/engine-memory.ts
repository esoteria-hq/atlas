// What Atlas knows, read from the engine in every build (`memory.overview`, `memory.files`): its
// memory files and the memory log as the page's view models, times as ISO. A part the engine
// couldn't read comes back null or named in `unavailable`, never as an empty section. Every
// change the page makes is the engine's too (`memory.edit`, `memory.remove`, `memory.restore`,
// `memory.add_line`, `memory.fix_line`, `memory.remove_line`, `memory.save_selling`, Heard, not
// yet kept's `memory.keep_heard` and `memory.dismiss_heard`, and Forget's `memory.forget`,
// `memory.markers` and `memory.remove_marker`; once it has forgotten, the page copy is emptied, so
// no page read before keeps the words on this computer): a refusal rejects with the engine's error, whose
// message is the page's `MemoryRefusal`. Each line carries the stored words that name it in every
// change and the words the engine shows the user.
import { answerOf } from "../../shared/engine-client";
import type {
  MemoryFilesResult,
  MemoryLine as WireLine,
  MemoryMarker as WireMarker,
} from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import type { MemoryFiles, MemoryLine, MemoryMarker } from "./memory";
import { emptyPageCopy } from "./page-copy";
import type { AtlasSources } from "./sources";

/** The memory reads and changes the engine serves. */
export type MemoryFromEngine =
  | "memoryOverview"
  | "memoryFiles"
  | "editMemory"
  | "removeMemory"
  | "restoreMemory"
  | "addLine"
  | "fixLine"
  | "removeLine"
  | "forgetEverywhere"
  | "memoryMarkers"
  | "removeMarker"
  | "restoreLine"
  | "saveSelling"
  | "keepHeard"
  | "dismissHeard";

const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
const isoOrNull = (seconds: number | null) => (seconds === null ? null : iso(seconds));
// An engine from before 2026-11-13 sends a marker's one topic and no `topics`.
const markerOf = (marker: WireMarker): MemoryMarker => ({
  id: marker.id,
  topic: (marker.topics?.length ? marker.topics : [marker.topic]).join(", "),
  at: iso(marker.at),
});
const lineOf = (line: WireLine): MemoryLine => ({
  text: line.text,
  shown: line.shown,
  source: line.source,
  at: isoOrNull(line.at),
});

export function memorySources(engine: EngineClient): Pick<AtlasSources, MemoryFromEngine> {
  return {
    memoryOverview: async () => {
      const { points, unavailable } = await engine.request("memory.overview", {});
      return {
        points: points.map((point) => ({
          id: point.id,
          text: point.text,
          shown: point.shown,
          group: point.group,
          kind: point.kind,
          source: point.source,
          at: isoOrNull(point.at),
          raw: point.raw,
        })),
        unavailable,
      };
    },
    memoryFiles: async () => filesOf(await engine.request("memory.files", {})),
    editMemory: async (id, text) => {
      await engine.once("memory.edit", { id, text });
    },
    removeMemory: async (id) => (await engine.once("memory.remove", { id }).then(answerOf)).undo,
    restoreMemory: async (undo) => {
      await engine.once("memory.restore", { undo });
    },
    addLine: async (file, text) =>
      (await engine.once("memory.add_line", { file, text }).then(answerOf)).added
        ? "added"
        : "already",
    fixLine: async (file, line, to) =>
      (await engine.once("memory.fix_line", { file, line, to }).then(answerOf)).undo,
    removeLine: async (file, text) =>
      (await engine.once("memory.remove_line", { file, text }).then(answerOf)).undo,
    forgetEverywhere: async (text) => {
      const { marker, still_in } = await engine.once("memory.forget", { text }).then(answerOf);
      await emptyPageCopy();
      return { marker: markerOf(marker), stillIn: still_in };
    },
    memoryMarkers: async () => (await engine.request("memory.markers", {})).markers.map(markerOf),
    removeMarker: async (id) => {
      await engine.once("memory.remove_marker", { id });
    },
    restoreLine: async (_file, undo) => {
      await engine.once("memory.restore", { undo });
    },
    saveSelling: async (key, value) => {
      await engine.once("memory.save_selling", { key, value });
    },
    keepHeard: async (key) => {
      await engine.once("memory.keep_heard", { key });
    },
    dismissHeard: async (key) => {
      await engine.once("memory.dismiss_heard", { key });
    },
  };
}

function filesOf(files: MemoryFilesResult): MemoryFiles {
  const { business, about, voice, learned } = files;
  return {
    archived:
      files.archived?.map((line) => ({
        text: line.text,
        shown: line.shown,
        source: line.source,
        at: isoOrNull(line.at),
        file: line.file,
        undo: line.undo,
        movedAt: iso(line.moved_at),
      })) ?? null,
    business: business && {
      lines: business.lines.map(lineOf),
      rewrittenAt: isoOrNull(business.rewritten_at),
      nextAt: isoOrNull(business.next_at),
      dropped: business.dropped.map((d) => ({
        text: d.text,
        shown: d.shown,
        why: d.why,
        at: iso(d.at),
        toShown: d.to_shown,
        undo: d.undo,
      })),
    },
    selling: files.selling,
    about: about && { lines: about.lines.map(lineOf), used: about.used, cap: about.cap },
    context: files.context && files.context.map(lineOf),
    preferences: files.preferences && files.preferences.map(lineOf),
    voice: voice && {
      lines: voice.lines,
      learned: voice.learned.map((l) => ({ line: l.line, at: isoOrNull(l.at) })),
      said: voice.said,
      readFrom: voice.read_from,
      readOn: voice.read_on,
      learnedAt: isoOrNull(voice.learned_at),
    },
    learned: learned && {
      lines: learned.lines.map((line) => ({
        key: line.key,
        text: line.text,
        shown: line.shown,
        file: line.file,
        source: line.source,
        reader: line.reader,
        at: iso(line.at),
        said: line.said,
      })),
      heard: learned.heard.map((line) => ({
        key: line.key,
        text: line.text,
        shown: line.shown,
        file: line.file,
        said: line.said,
        heardIn: line.heard_in,
        heardFrom: line.heard_from,
        at: iso(line.at),
      })),
    },
  };
}
