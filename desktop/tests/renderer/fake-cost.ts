// Default `cost.read` stand-in for renderer tests.
import type { RpcMethods } from "../../src/contract/generated";

export const DEFAULT_COST_READ: RpcMethods["cost.read"]["result"] = {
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
