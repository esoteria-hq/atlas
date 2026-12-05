// The money the fake engine reads for the window: the month at a glance (`financial.summary`,
// `worth.tally`) and Finance's money picture (`finance.picture`).
import type { FinancePicture, WorthTallyResult } from "../../src/contract/generated";
import type { Handler } from "./fake-approval-cards-engine";
import { NO_FINANCIAL } from "./fake-home-reads";

type MoneyMethod = "financial.summary" | "worth.tally" | "finance.picture";

export class FakeMoneyReads {
  /** The month at a glance before any supported financial outcome. */
  financial = structuredClone(NO_FINANCIAL);
  tally: WorthTallyResult = { month: "2026-10", figures: [], answers: 0 };
  /** What `finance.picture` answers to each ask; null leaves it unanswered, the apps still read. */
  picture: FinancePicture | null = null;

  readonly handlers: { [M in MoneyMethod]: Handler<M> } = {
    "financial.summary": (_params, { answer }) => answer(structuredClone(this.financial)),
    "worth.tally": (_params, { answer }) => answer(structuredClone(this.tally)),
    "finance.picture": (_params, { answer }) => {
      if (this.picture) answer(structuredClone(this.picture));
    },
  };
}
