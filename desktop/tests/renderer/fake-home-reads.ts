// What the fake engine answers Home's money and starters reads with until a test sets its own.
import type { FinancialSummary, StartersTodayResult } from "../../src/contract/generated";

export const NO_FINANCIAL: FinancialSummary = { month: "2026-10", in_play: [], realized: [] };

export const NO_STARTERS: StartersTodayResult = {
  from_day: [],
  to_try: [],
  written: false,
  preparing: false,
};
