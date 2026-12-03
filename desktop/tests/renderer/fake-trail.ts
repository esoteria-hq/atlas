// A fake of the Trail behind the sources: records dated from the fake's now, served live first and
// then newest first, `pageSize` at a time, with the whole Trail's counts, today's and the month's; `unreadable`
// names the stores it says it couldn't read.
import type { AtlasSources } from "../../src/renderer/api/sources";
import type { MonthBy, TrailPage, TrailRecord } from "../../src/renderer/api/trail";
import { dayKeyOf } from "../../src/renderer/lib/time";

export interface FakeRecord extends Omit<TrailRecord, "at"> {
  /** Hours before the fake's now; null when the record says no time. */
  hoursAgo: number | null;
}

export class FakeTrail {
  unreadable: string[] = [];
  /** Every page asked for, by where it starts. */
  readonly reads: (string | null)[] = [];
  private readonly records: TrailRecord[];

  constructor(
    records: FakeRecord[],
    private readonly now: Date,
    private readonly pageSize = 50,
  ) {
    this.records = records
      .map(({ hoursAgo, ...record }) => ({
        ...record,
        at: hoursAgo === null ? null : new Date(now.getTime() - hoursAgo * 3_600_000).toISOString(),
      }))
      .sort(
        (a, b) => Number(!!b.live) - Number(!!a.live) || (b.at ?? "").localeCompare(a.at ?? ""),
      );
  }

  get sources(): Pick<AtlasSources, "trail"> {
    return { trail: async (before) => this.page(before) };
  }

  private page(before: string | null): TrailPage {
    this.reads.push(before);
    const from = before === null ? 0 : this.records.findIndex((r) => (r.at ?? "") < before);
    const records = from < 0 ? [] : this.records.slice(from, from + this.pageSize);
    const last = records.at(-1);
    const more = from >= 0 && from + this.pageSize < this.records.length;
    const today = (kind: TrailRecord["kind"]) =>
      this.records.filter(
        (r) => r.kind === kind && r.at && dayKeyOf(new Date(r.at)) === dayKeyOf(this.now),
      ).length;
    const count = (kind: TrailRecord["kind"]) => this.records.filter((r) => r.kind === kind).length;
    return {
      records,
      next: more && last?.at ? last.at : null,
      counts: { made: count("made"), did: count("did"), learned: count("learned") },
      today: { did: today("did"), made: today("made") },
      month: this.month(),
      unreadable: [...this.unreadable],
    };
  }

  /** The whole Trail's actions in the user's name this month, by say-so, whatever the page. */
  private month(): MonthBy[] {
    const first = new Date(this.now.getFullYear(), this.now.getMonth(), 1).getTime();
    const month = new Map<string, MonthBy>();
    for (const r of this.records) {
      if (!r.out || !r.at || Date.parse(r.at) < first) continue;
      const key = JSON.stringify(r.by ?? null);
      month.set(key, { ...(r.by ? { by: r.by } : {}), count: (month.get(key)?.count ?? 0) + 1 });
    }
    return [...month.values()];
  }
}

/** Opens every day's folded housekeeping on What Atlas did, so its rows can be pressed. */
export async function unfoldTrail(user: { click: (el: Element) => Promise<void> }) {
  const { screen } = await import("@testing-library/react");
  await screen.findByRole("heading", { level: 1, name: "What Atlas did" });
  const folds = await screen
    .findAllByRole("button", { name: /^Behind the scenes/, expanded: false })
    .catch(() => []);
  for (const fold of folds) await user.click(fold);
}
