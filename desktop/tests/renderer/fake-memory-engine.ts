// What Atlas knows as the engine serves it (`memory.overview`, `memory.files`) and changes it
// (`memory.edit`, `memory.remove`, `memory.restore`, `memory.add_line`, `memory.fix_line`,
// `memory.remove_line`, `memory.save_selling`, `memory.keep_heard`, `memory.dismiss_heard`,
// `memory.forget`, `memory.markers`, `memory.remove_marker`): empty until a test fills it, every
// change kept so the page reads it back, a read a test can make fail and a change it can make
// refuse.
import type {
  ForgetStore,
  MemoryFilesResult,
  MemoryLine,
  MemoryMarker,
  MemoryOverviewResult,
  MemoryPoint,
  RpcMethods,
} from "../../src/contract/generated";
import { RPC_ERROR_CODES, SELLING_LABELS } from "../../src/contract/generated";

type Read = "memory.overview" | "memory.files" | "memory.markers";
type Write =
  | "memory.edit"
  | "memory.remove"
  | "memory.restore"
  | "memory.add_line"
  | "memory.fix_line"
  | "memory.remove_line"
  | "memory.save_selling"
  | "memory.keep_heard"
  | "memory.dismiss_heard"
  | "memory.forget"
  | "memory.remove_marker";
type Handlers = {
  [M in Read | Write]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};

/** Every memory file read and empty. */
export const NO_MEMORY_FILES: MemoryFilesResult = {
  archived: [],
  business: { lines: [], rewritten_at: null, next_at: null, dropped: [] },
  selling: [],
  about: { lines: [], used: 0, cap: 4000 },
  context: [],
  preferences: [],
  voice: { lines: [], learned: [], said: [], read_from: null, read_on: null, learned_at: null },
  learned: { lines: [], heard: [] },
};

type LineFile = "about" | "context" | "preferences" | "business" | "voice";

/** What puts a line back: the point or the file's line, where it stood, and what replaced it. */
type Undo =
  | { point: MemoryPoint; at: number }
  | { file: LineFile; text: string; at: number; now: string | null };

export class FakeMemoryEngine {
  overview: MemoryOverviewResult = { points: [], unavailable: [] };
  files: MemoryFilesResult = structuredClone(NO_MEMORY_FILES);
  /** The "don't relearn" markers Forget kept. */
  markers: MemoryMarker[] = [];
  /** The stores Forget answers still hold the words, as a check that found them would. */
  stillIn: ForgetStore[] = [];
  /** True refuses every read, as an engine that can't read memory at all. */
  failing = false;
  /** What a change refuses with, by its method: the refusal ("full", "changed", …). */
  readonly refuse = new Map<Write, string>();
  private readonly undos = new Map<string, Undo>();
  /** How each line the files held was shown, by its stored words. */
  private readonly shownAs = new Map<string, string>();

  readonly handlers: Handlers = {
    "memory.overview": (_params, { answer, refuse }) =>
      this.failing ? refuse(FAILED) : answer(structuredClone(this.overview)),
    "memory.files": (_params, { answer, refuse }) =>
      this.failing ? refuse(FAILED) : answer(structuredClone(this.files)),
    "memory.markers": (_params, { answer }) => answer({ markers: structuredClone(this.markers) }),
    "memory.edit": (params, exchange) =>
      this.change("memory.edit", exchange, () => {
        this.overview.points = this.overview.points.map((p) =>
          p.id !== params.id
            ? p
            : p.raw !== null
              ? {
                  ...p,
                  raw: params.text,
                  text: `${p.text.split(":")[0]}: ${params.text}`,
                  shown: `${p.shown.split(":")[0]}: ${params.text}`,
                }
              : { ...p, text: params.text, shown: params.text, source: { kind: "corrected" } },
        );
        return {};
      }),
    "memory.remove": ({ id }, exchange) =>
      this.change("memory.remove", exchange, () => {
        const at = this.overview.points.findIndex((p) => p.id === id);
        const point = this.overview.points[at];
        if (!point) throw new Error("changed");
        this.overview.points = this.overview.points.filter((p) => p.id !== id);
        return { undo: this.keep({ point, at }) };
      }),
    "memory.restore": ({ undo }, exchange) =>
      this.change("memory.restore", exchange, () => {
        const archived = this.files.archived?.find((line) => line.undo === undo);
        if (archived) {
          if (archived.file === "selling") {
            const field = Object.entries(SELLING_LABELS).find(([, label]) =>
              archived.text.startsWith(`${label}:`),
            );
            if (!field) throw new Error("changed");
            const [key, label] = field;
            this.files.selling = [
              ...(this.files.selling ?? []).filter((value) => value.key !== key),
              {
                key,
                value: archived.text.slice(label.length + 1).trim(),
                shown: archived.shown.slice(label.length + 1).trim(),
              },
            ];
          } else this.setLines(archived.file, (lines) => [...lines, archived.text]);
          this.files.archived = this.files.archived?.filter((line) => line !== archived);
          return {};
        }
        const back = this.undos.get(undo);
        if (!back) throw new Error("changed");
        if ("point" in back) this.overview.points.splice(back.at, 0, back.point);
        else if (back.now === null)
          this.setLines(back.file, (l) => [...l.slice(0, back.at), back.text, ...l.slice(back.at)]);
        else this.setLines(back.file, (l) => l.map((t) => (t === back.now ? back.text : t)));
        return {};
      }),
    "memory.add_line": ({ file, text }, exchange) =>
      this.change("memory.add_line", exchange, () => {
        if (this.lines(file).includes(text)) return { added: false };
        this.setLines(file, (lines) => [...lines, text]);
        return { added: true };
      }),
    "memory.fix_line": ({ file, line, to }, exchange) =>
      this.change("memory.fix_line", exchange, () => {
        const at = this.lines(file).indexOf(line);
        if (at < 0) throw new Error("changed");
        this.setLines(file, (lines) => lines.map((t) => (t === line ? to : t)));
        return { undo: this.keep({ file, text: line, at, now: to }) };
      }),
    "memory.remove_line": ({ file, text }, exchange) =>
      this.change("memory.remove_line", exchange, () => {
        const at = this.lines(file).indexOf(text);
        if (at < 0) return { undo: null };
        this.setLines(file, (lines) => lines.filter((t) => t !== text));
        return { undo: this.keep({ file, text, at, now: null }) };
      }),
    "memory.keep_heard": ({ key }, exchange) =>
      this.change("memory.keep_heard", exchange, () => {
        const heard = this.decide(key);
        this.setLines(heard.file === "selling" ? "business" : heard.file, (lines) => [
          ...lines,
          heard.text,
        ]);
        return {};
      }),
    "memory.dismiss_heard": ({ key }, exchange) =>
      this.change("memory.dismiss_heard", exchange, () => {
        this.decide(key);
        return {};
      }),
    "memory.forget": ({ text }, exchange) =>
      this.change("memory.forget", exchange, () => {
        this.overview.points = this.overview.points.filter((p) => p.text !== text);
        for (const file of ["about", "context", "preferences", "business"] as const)
          this.setLines(file, (lines) => lines.filter((t) => t !== text));
        if (this.files.learned)
          this.files.learned.lines = this.files.learned.lines.filter((line) => line.text !== text);
        if (this.files.business)
          this.files.business.dropped = this.files.business.dropped.filter(
            (line) => line.text !== text,
          );
        if (this.files.archived)
          this.files.archived = this.files.archived.filter((line) => line.text !== text);
        const topic = topicOf(text);
        const marker = { id: this.markers.length + 1, topic, topics: [topic], at: 1_791_000_000 };
        this.markers = [...this.markers, marker];
        return { marker, still_in: this.stillIn };
      }),
    "memory.remove_marker": ({ id }, exchange) =>
      this.change("memory.remove_marker", exchange, () => {
        this.markers = this.markers.filter((m) => m.id !== id);
        return {};
      }),
    "memory.save_selling": ({ key, value }, exchange) =>
      this.change("memory.save_selling", exchange, () => {
        const others = (this.files.selling ?? []).filter((f) => f.key !== key);
        this.files.selling = value ? [...others, { key, value, shown: value }] : others;
        return {};
      }),
  };

  /** Answers a change, or refuses it with the test's refusal or the one it throws. */
  private change<M extends Write>(
    method: M,
    { answer, refuse }: Parameters<Handlers[M]>[1],
    act: () => RpcMethods[M]["result"],
  ) {
    const refusal = this.refuse.get(method);
    if (refusal) return refuse({ code: RPC_ERROR_CODES.MEMORY_REFUSED, message: refusal });
    try {
      answer(act());
    } catch (error) {
      refuse({ code: RPC_ERROR_CODES.MEMORY_REFUSED, message: (error as Error).message });
    }
  }

  /** The heard line `key` names, off the list; refused as changed when it isn't there. */
  private decide(key: string) {
    const learned = this.files.learned;
    const heard = learned?.heard.find((h) => h.key === key);
    if (!learned || !heard) throw new Error("changed");
    learned.heard = learned.heard.filter((h) => h !== heard);
    return heard;
  }

  private keep(undo: Undo): string {
    const key = `undo-${this.undos.size + 1}`;
    this.undos.set(key, undo);
    return key;
  }

  /** A file's lines by their stored words, each one's shown words remembered. */
  private lines(file: LineFile): string[] {
    const { files } = this;
    if (file === "voice") return files.voice?.lines ?? [];
    const lines = file === "preferences" || file === "context" ? files[file] : files[file]?.lines;
    for (const line of lines ?? []) this.shownAs.set(line.text, line.shown);
    return (lines ?? []).map((line) => line.text);
  }

  private setLines(file: LineFile, change: (lines: string[]) => string[]) {
    const lines = change(this.lines(file));
    // A line the engine showed or put away keeps how it is shown; a new one is shown as written.
    const told = (text: string): MemoryLine => ({
      text,
      shown: this.shownAs.get(text) ?? text,
      source: { kind: "told" },
      at: null,
    });
    const { files } = this;
    if (file === "voice" && files.voice) files.voice.lines = lines;
    else if (file === "preferences") files.preferences = lines.map(told);
    else if (file === "context") files.context = lines.map(told);
    else if (file === "about" && files.about) files.about.lines = lines.map(told);
    else if (file === "business" && files.business) files.business.lines = lines.map(told);
  }
}

/** A marker's topic as the engine makes one: the line's longer words, at most four. */
const topicOf = (text: string) =>
  text
    .split(/[^\p{L}\p{N}']+/u)
    .filter((w) => w.length > 3)
    .slice(0, 4)
    .join(" ");

const FAILED = { code: RPC_ERROR_CODES.INTERNAL_ERROR, message: "Memory can't be read." };
