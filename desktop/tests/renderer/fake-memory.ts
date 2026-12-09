// A fake of what Atlas remembers, behind the Memory sources; every change is recorded and kept.
import type {
  AddableFile,
  MemoryFile,
  MemoryFiles,
  MemoryMarkerItem,
  MemoryPointItem,
} from "../../src/renderer/api/memory";
import type { AtlasSources } from "../../src/renderer/api/sources";

export class FakeMemory {
  /** Every change, in order. */
  readonly calls: string[] = [];
  /** The parts of the overview Atlas couldn't read. */
  unavailable: string[] = [];
  /** True makes every read fail, as when Atlas can't be reached. */
  failing = false;
  /** What each change refuses with, by its name ("edit", "addLine", …). */
  readonly refuse = new Map<string, string>();
  private readonly gone = new Map<string, MemoryPointItem>();
  /** The "don't relearn" markers Forget kept. */
  markers: MemoryMarkerItem[] = [];

  /** Status returned by refreshVoice(). */
  voiceRefreshStatus: "started" | "already_running" | "no_mail" | "disabled" | "held" = "started";

  constructor(
    public points: MemoryPointItem[],
    public files: MemoryFiles,
  ) {}

  private decide(key: string) {
    const learned = this.files.learned;
    if (learned) {
      this.files = {
        ...this.files,
        learned: { ...learned, heard: learned.heard.filter((h) => h.key !== key) },
      };
    }
  }

  get sources(): Partial<AtlasSources> {
    const change = (name: string, call: string) => {
      const refusal = this.refuse.get(name);
      if (refusal) throw new Error(refusal);
      this.calls.push(call);
    };
    const read = <T>(value: () => T) => {
      if (this.failing) throw new Error("Atlas can't be reached");
      return value();
    };
    return {
      memoryOverview: async () =>
        read(() => ({ points: this.points, unavailable: this.unavailable })),
      editMemory: async (id, text) => {
        change("edit", `edit ${id}: ${text}`);
        this.points = this.points.map((p) => (p.id === id ? { ...p, text } : p));
      },
      removeMemory: async (id) => {
        change("remove", `remove ${id}`);
        const point = this.points.find((p) => p.id === id);
        if (point) this.gone.set(id, point);
        this.points = this.points.filter((p) => p.id !== id);
        return id;
      },
      restoreMemory: async (undo) => {
        change("restore", `restore ${undo}`);
        const back = this.gone.get(undo);
        if (back) this.points = [...this.points, back];
      },
      memoryFiles: async () => read(() => this.files),
      addLine: async (file: AddableFile, text) => {
        change("addLine", `add ${file}: ${text}`);
        return "added";
      },
      fixLine: async (file: MemoryFile, from, to) => {
        change("fixLine", `fix ${file}: ${from} → ${to}`);
        return file === "voice" ? `${file}:${from}` : null;
      },
      removeLine: async (file: MemoryFile, text) => {
        change("removeLine", `remove ${file}: ${text}`);
        return `${file}:${text}`;
      },
      forgetEverywhere: async (text) => {
        change("forgetEverywhere", `forget everywhere: ${text}`);
        const marker = { id: this.markers.length + 1, topic: text, at: "2026-10-09T09:30:00.000Z" };
        this.markers = [...this.markers, marker];
        return { marker, stillIn: [] };
      },
      memoryMarkers: async () => read(() => this.markers),
      removeMarker: async (id) => {
        change("removeMarker", `remove marker ${id}`);
        this.markers = this.markers.filter((m) => m.id !== id);
      },
      restoreLine: async (file: MemoryFile, undo) => {
        change("restoreLine", `restore ${file}: ${undo}`);
      },
      saveSelling: async (key, value) => {
        change("saveSelling", `sell ${key}: ${value}`);
      },
      keepHeard: async (key) => {
        change("keepHeard", `keep ${key}`);
        this.decide(key);
      },
      dismissHeard: async (key) => {
        change("dismissHeard", `dismiss ${key}`);
        this.decide(key);
      },
      refreshVoice: async () => {
        change("refreshVoice", "refresh voice");
        return this.voiceRefreshStatus;
      },
    };
  }
}

/** Every memory file empty, for a test to fill the ones it needs. */
export const NO_FILES: MemoryFiles = {
  archived: [],
  business: { lines: [], rewrittenAt: null, nextAt: null, dropped: [] },
  selling: [],
  about: { lines: [], used: 0, cap: 1375 },
  context: [],
  preferences: [],
  voice: { lines: [], learned: [], said: [], readFrom: null, readOn: null, learnedAt: null },
  learned: { lines: [], heard: [] },
};
