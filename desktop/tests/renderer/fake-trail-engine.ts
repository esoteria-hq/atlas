// What Atlas did as the engine serves it (`trail.list`, `trail.read`, `trail.shown`, `trail.undo`): the records a test seeds, in
// the wire's shape, and every file Atlas published (as the engine lists published files), served
// live first and then newest first, `pageSize` at a time behind an "at|id" cursor, narrowed by
// words as the engine narrows them, with the whole month's actions in the user's name; rows marked seen stay seen; the Results Home says it drew are
// kept in order, and so is each report of the cards that were on screen (`card.seen`).
import type {
  ArtifactView,
  RpcMethods,
  SeenCard,
  TrailListResult,
  TrailRecord as WireRecord,
} from "../../src/contract/generated";

type Method = "trail.list" | "trail.read" | "trail.shown" | "card.seen" | "trail.undo";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: { answer(result: RpcMethods[M]["result"]): void },
  ) => void;
};

/** A record as the engine sends it, with what a test leaves out filled in. */
export function wireRecord(
  record: Pick<WireRecord, "id" | "kind" | "at" | "text"> & Partial<WireRecord>,
): WireRecord {
  return {
    detail: null,
    origin: null,
    live: null,
    link: null,
    out: false,
    by: null,
    value: null,
    answer: false,
    sent: null,
    run: null,
    seen: true,
    opens: null,
    went_without_card: false,
    ...record,
  };
}

export class FakeTrailEngine {
  records: WireRecord[] = [];
  pageSize = 50;
  unreadable: TrailListResult["unreadable"] = [];
  /** The ids `trail.read` marked, in order. */
  readonly read: string[] = [];
  /** The ids `trail.shown` said Home drew, in order. */
  readonly shown: string[] = [];
  /** Each `card.seen` report's cards, one entry per report, in order. */
  readonly seenReports: SeenCard[][] = [];

  /** `files`: the files Atlas published, each on the Trail as something it made. */
  constructor(private readonly files: () => Iterable<ArtifactView> = () => []) {}

  private all(): WireRecord[] {
    const seeded = new Set(this.records.map((r) => r.id));
    const made = [...this.files()]
      .map((f) =>
        wireRecord({
          id: `file:${f.id}`,
          kind: "made",
          at: f.created_at,
          text: f.name,
          origin: "file",
          link: { to: "file", id: f.id, tab: null },
        }),
      )
      .filter((r) => !seeded.has(r.id));
    return [...this.records, ...made];
  }

  readonly handlers: Handlers = {
    "trail.list": (params, { answer }) => answer(this.page(params)),
    "trail.read": ({ ids }, { answer }) => {
      this.read.push(...ids);
      this.records = this.records.map((r) => (ids.includes(r.id) ? { ...r, seen: true } : r));
      answer({});
    },
    "trail.shown": ({ ids }, { answer }) => {
      this.shown.push(...ids);
      answer({});
    },
    "card.seen": ({ cards }, { answer }) => {
      this.seenReports.push(cards);
      answer({});
    },
    "trail.undo": ({ id }, { answer }) => {
      this.undone.push(id);
      const said = this.undoAnswer;
      if (said.undone)
        this.records = this.records.map((r) =>
          r.id === id ? { ...r, undo: "undone", detail: said.said } : r,
        );
      answer(said);
    },
  };

  /** What `trail.undo` answers; an Undo that took marks its record undone, its About then saying
   * what is true now, as the engine's does. */
  undoAnswer: RpcMethods["trail.undo"]["result"] = { undone: true, said: "Done." };
  /** The ids `trail.undo` was asked to undo, in order. */
  readonly undone: string[] = [];

  private page(params: RpcMethods["trail.list"]["params"]): TrailListResult {
    const words = params.words?.trim().toLowerCase() ?? "";
    const all = this.all().sort(
      (a, b) => Number(!!b.live) - Number(!!a.live) || (b.at ?? 0) - (a.at ?? 0),
    );
    const found = all.filter(
      (r) =>
        (!params.unseen_results || (r.went_without_card && !r.seen)) &&
        (!params.kind || r.kind === params.kind) &&
        [r.text, r.detail ?? "", r.sent?.subject ?? "", r.sent?.body ?? "", ...(r.sent?.to ?? [])]
          .join(" ")
          .toLowerCase()
          .includes(words),
    );
    const after = params.before ? Number(params.before.split("|")[0]) : Infinity;
    const rest = found.filter((r) => !params.before || (!r.live && (r.at ?? 0) < after));
    const size = params.limit ?? this.pageSize;
    const records = rest.slice(0, Math.min(size, this.pageSize));
    const last = records.at(-1);
    const today = new Date().toDateString();
    const todays = (kind: WireRecord["kind"]) =>
      all.filter((r) => r.kind === kind && r.at && new Date(r.at * 1000).toDateString() === today)
        .length;
    const count = (kind: WireRecord["kind"]) => all.filter((r) => r.kind === kind).length;
    return {
      records: structuredClone(records),
      next: rest.length > records.length && last ? `${last.at}|${last.id}` : null,
      counts: { made: count("made"), did: count("did"), learned: count("learned") },
      today: { did: todays("did"), made: todays("made") },
      month: this.month(all),
      unreadable: [...this.unreadable],
    };
  }

  /** The whole Trail's actions in the user's name this month, by say-so, as the engine counts
   * them whatever the page. */
  private month(all: readonly WireRecord[]): TrailListResult["month"] {
    const now = new Date();
    const first = new Date(now.getFullYear(), now.getMonth(), 1).getTime() / 1000;
    const month = new Map<string, TrailListResult["month"][number]>();
    for (const r of all) {
      if (!r.out || r.at === null || r.at < first) continue;
      const key = JSON.stringify(r.by);
      const had = month.get(key);
      month.set(key, { by: r.by, count: (had?.count ?? 0) + 1 });
    }
    return [...month.values()];
  }
}
