// A fake of the Trail behind the sources: records dated from the fake's now, live first then newest
// first.
import type { AtlasSources } from "../../src/renderer/api/sources";
import type {
  MonthBy,
  TrailAttribution,
  TrailDisplay,
  TrailEntry,
  TrailFlags,
  TrailPage,
  TrailReceipt,
  TrailValue,
} from "../../src/renderer/api/trail";
import { dayKeyOf } from "../../src/renderer/lib/time";

export interface FakeRecord
  extends
    Omit<TrailEntry, "at">,
    TrailDisplay,
    TrailFlags,
    TrailAttribution,
    TrailReceipt,
    TrailValue {
  /** Hours before the fake's now; null when the record says no time. */
  hoursAgo: number | null;
}

export class FakeTrail {
  unreadable: string[] = [];
  /** Every page asked for, by where it starts. */
  readonly reads: (string | null)[] = [];
  private readonly records: TrailEntry[];

  constructor(
    records: FakeRecord[],
    private readonly now: Date,
    private readonly pageSize = 50,
  ) {
    this.records = records
      .map(
        ({
          hoursAgo,
          detail,
          live,
          from,
          covers,
          link,
          ack,
          out,
          wentWithoutCard,
          doneForYou,
          unseen,
          by,
          inboxRun,
          yes,
          undo,
          area,
          sent,
          opens,
          changed,
          worth,
          financial,
          display,
          flags,
          attribution,
          receipt,
          value,
          ...record
        }): TrailEntry => {
          const mergedDisplay: TrailDisplay = {
            ...(detail !== undefined ? { detail } : {}),
            ...(live !== undefined ? { live } : {}),
            ...(from !== undefined ? { from } : {}),
            ...(covers !== undefined ? { covers } : {}),
            ...(link !== undefined ? { link } : {}),
            ...display,
          };
          const mergedFlags: TrailFlags = {
            ...(ack !== undefined ? { ack } : {}),
            ...(out !== undefined ? { out } : {}),
            ...(wentWithoutCard !== undefined ? { wentWithoutCard } : {}),
            ...(doneForYou !== undefined ? { doneForYou } : {}),
            ...(unseen !== undefined ? { unseen } : {}),
            ...flags,
          };
          const mergedAttribution: TrailAttribution = {
            ...(by !== undefined ? { by } : {}),
            ...(inboxRun !== undefined ? { inboxRun } : {}),
            ...(yes !== undefined ? { yes } : {}),
            ...(undo !== undefined ? { undo } : {}),
            ...(area !== undefined ? { area } : {}),
            ...attribution,
          };
          const mergedReceipt: TrailReceipt = {
            ...(sent !== undefined ? { sent } : {}),
            ...(opens !== undefined ? { opens } : {}),
            ...(changed !== undefined ? { changed } : {}),
            ...receipt,
          };
          const mergedValue: TrailValue = {
            ...(worth !== undefined ? { worth } : {}),
            ...(financial !== undefined ? { financial } : {}),
            ...value,
          };
          return {
            ...record,
            at:
              hoursAgo === null
                ? null
                : new Date(now.getTime() - hoursAgo * 3_600_000).toISOString(),
            ...(Object.keys(mergedDisplay).length ? { display: mergedDisplay } : {}),
            ...(Object.keys(mergedFlags).length ? { flags: mergedFlags } : {}),
            ...(Object.keys(mergedAttribution).length ? { attribution: mergedAttribution } : {}),
            ...(Object.keys(mergedReceipt).length ? { receipt: mergedReceipt } : {}),
            ...(Object.keys(mergedValue).length ? { value: mergedValue } : {}),
          };
        },
      )
      .sort(
        (a, b) =>
          Number(!!b.display?.live) - Number(!!a.display?.live) ||
          (b.at ?? "").localeCompare(a.at ?? ""),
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
    const today = (kind: TrailEntry["kind"]) =>
      this.records.filter(
        (r) => r.kind === kind && r.at && dayKeyOf(new Date(r.at)) === dayKeyOf(this.now),
      ).length;
    const count = (kind: TrailEntry["kind"]) => this.records.filter((r) => r.kind === kind).length;
    return {
      records,
      next: more && last?.at ? last.at : null,
      counts: { made: count("made"), did: count("did"), learned: count("learned") },
      today: { did: today("did"), made: today("made") },
      month: this.month(),
      unreadable: [...this.unreadable],
    };
  }

  private month(): MonthBy[] {
    const first = new Date(this.now.getFullYear(), this.now.getMonth(), 1).getTime();
    const month = new Map<string, MonthBy>();
    for (const r of this.records) {
      if (!r.flags?.out || !r.at || Date.parse(r.at) < first) continue;
      const by = r.attribution?.by;
      const key = JSON.stringify(by ?? null);
      month.set(key, { ...(by ? { by } : {}), count: (month.get(key)?.count ?? 0) + 1 });
    }
    return [...month.values()];
  }
}

/** Opens every day's folded housekeeping on What Atlas did, so its rows can be pressed. */
export async function unfoldTrail(user: { click: (el: Element) => Promise<void> }) {
  const { screen } = await import("@testing-library/react");
  await screen.findByRole("heading", { level: 1, name: "Activity" });
  const folds = await screen
    .findAllByRole("button", { name: /^Behind the scenes/, expanded: false })
    .catch(() => []);
  for (const fold of folds) await user.click(fold);
}
