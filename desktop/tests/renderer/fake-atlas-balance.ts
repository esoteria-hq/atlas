// The fake engine's Atlas balance (`balance.read`): the $1,000.00 testing grant every Profile
// starts with, until a test sets another read.
import type { AtlasBalance } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export class FakeAtlasBalance {
  /** What `balance.read` answers. */
  read: AtlasBalance = {
    available_micro_usd: 1_000_000_000,
    held_micro_usd: 0,
    entries: [
      {
        id: "testing-grant",
        kind: "grant",
        amount_micro_usd: 1_000_000_000,
        at: Date.UTC(2026, 9, 9, 15, 0) / 1000,
        quote_id: null,
      },
    ],
  };

  readonly handlers: Pick<FakeEngine["handlers"], "balance.read"> = {
    "balance.read": (_params, { answer }) => answer(structuredClone(this.read)),
  };
}
