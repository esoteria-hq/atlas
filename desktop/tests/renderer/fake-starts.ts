// Each work area's starts as the engine serves them (`can.list`, `can.pin`, `can.unpin`): the
// desktop's table (the engine's is the same rows), each start as old as the table unless a test
// dates it, with when a chat was last started with it and the pins, four an area at most.
import { AREAS } from "../../src/renderer/app/work/areas";
import type { CanListResult, RpcMethods } from "../../src/contract/generated";

type Method = "can.list" | "can.pin" | "can.unpin";
type Handlers = {
  [M in Method]: (
    params: RpcMethods[M]["params"],
    exchange: {
      answer(result: RpcMethods[M]["result"]): void;
      refuse(error: { code: number; message: string }): void;
    },
  ) => void;
};
type Area = RpcMethods["can.list"]["params"]["area"];

/** The day the engine dates the table's rows, in epoch seconds. */
export const TABLE_DAY = Date.parse("2026-11-13T00:00:00Z") / 1000;

export class FakeStarts {
  /** When a start came to Atlas, epoch seconds, by id; the table's day for any other. */
  readonly addedAt = new Map<string, number>();
  /** When a chat was last started with a start, epoch seconds, by id. */
  readonly lastUsedAt = new Map<string, number>();
  readonly pins = new Map<Area, string[]>();
  /** True: `can.list` is refused, as an engine that can't read it. */
  failing = false;

  list(area: Area): CanListResult {
    const pins = this.pins.get(area) ?? [];
    const rows = AREAS.find((one) => one.id === area)?.starters ?? [];
    const rank = (id: string) => (pins.includes(id) ? pins.indexOf(id) : pins.length);
    return {
      starts: [...rows]
        .sort((a, b) => rank(a.id) - rank(b.id))
        .map((row) => ({
          id: row.id,
          skill: row.skill,
          title: row.title,
          say: row.say,
          whole: row.whole,
          ends: row.ends ? [...row.ends] : null,
          kind: row.kind,
          acts: row.acts,
          needs: row.needs ?? null,
          app: row.app ?? null,
          mark: row.mark ?? null,
          added_at: this.addedAt.get(row.id) ?? TABLE_DAY,
          last_used_at: this.lastUsedAt.get(row.id) ?? null,
          pinned: pins.includes(row.id),
        })),
    };
  }

  readonly handlers: Handlers = {
    "can.list": ({ area }, { answer, refuse }) =>
      this.failing
        ? refuse({ code: -32603, message: "Atlas couldn't read the starts." })
        : answer(this.list(area)),
    "can.pin": ({ area, id }, { answer, refuse }) => {
      const pins = this.pins.get(area) ?? [];
      if (pins.includes(id)) return answer(this.list(area));
      if (pins.length >= 4)
        return refuse({ code: -32602, message: "Four starts are pinned here already." });
      this.pins.set(area, [...pins, id]);
      answer(this.list(area));
    },
    "can.unpin": ({ area, id }, { answer }) => {
      this.pins.set(
        area,
        (this.pins.get(area) ?? []).filter((one) => one !== id),
      );
      answer(this.list(area));
    },
  };
}
