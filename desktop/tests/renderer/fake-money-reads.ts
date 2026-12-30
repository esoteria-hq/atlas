// The money the fake engine reads for the window: the month at a glance (`financial.summary`,
// `worth.tally`) and Finance's money picture (`finance.picture`).
import type { FinancePicture, RpcMethods, WorthTallyResult } from "../../src/contract/generated";
import type { Handler } from "./fake-approval-cards-engine";
import { NO_FINANCIAL } from "./fake-home-reads";

type MoneyMethod = "financial.summary" | "worth.tally" | "finance.picture";

export const ZERO_COST: RpcMethods["cost.read"]["result"] = {
  model_billed_usd: 0,
  paid_tools_estimated_usd: 0,
  research_usage: [],
  computer_estimated_usd: 0,
  reserved_or_uncertain_usd: 0,
  infrastructure_uncertain: true,
  pricing_configured: false,
  storage_month_estimated_usd: null,
  server_month_estimated_usd: null,
  input_tokens: 0,
  cached_tokens: 0,
  output_tokens: 0,
  reasoning_tokens: 0,
};

export class FakeMoneyReads {
  /** The month at a glance before any supported financial outcome. */
  financial = structuredClone(NO_FINANCIAL);
  /** One area's own share of it; an area with none has no money of its own. */
  byArea: Partial<Record<string, typeof this.financial>> = {};
  tally: WorthTallyResult = { month: "2026-10", figures: [], answers: 0 };
  /** What `finance.picture` answers to each ask; null leaves it unanswered, the apps still read. */
  picture: FinancePicture | null = null;

  readonly handlers: { [M in MoneyMethod]: Handler<M> } = {
    "financial.summary": ({ area }, { answer }) =>
      answer(structuredClone(area ? (this.byArea[area] ?? NO_FINANCIAL) : this.financial)),
    "worth.tally": (_params, { answer }) => answer(structuredClone(this.tally)),
    "finance.picture": (_params, { answer }) => {
      if (this.picture) answer(structuredClone(this.picture));
    },
  };
}
