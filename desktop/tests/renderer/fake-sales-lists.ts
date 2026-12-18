// Sales' campaigns and the lists Atlas fills, as an engine with none of either answers them.
import type { Handler } from "./fake-approval-cards-engine";

type Method =
  | "campaign.list"
  | "campaign.get"
  | "prospect_list.list"
  | "prospect_list.rows"
  | "sales.summary"
  | "sales.campaigns_health";

export const salesListHandlers: { [M in Method]: Handler<M> } = {
  "campaign.list": (_, { answer }) => answer({ campaigns: [] }),
  "campaign.get": (_, { refuse }) => refuse({ code: -32602, message: "No scripted campaign" }),
  "prospect_list.list": (_, { answer }) => answer({ lists: [] }),
  "prospect_list.rows": (_, { refuse }) =>
    refuse({ code: -32602, message: "That list doesn't exist." }),
  "sales.summary": (_, { answer }) =>
    answer({
      primary_currency: null,
      currencies: [],
      active_campaigns: 0,
      replies_booked: 0,
      funnel: [],
      deal_mix: [],
      velocity: [],
      velocity_pct: null,
      enrichment: null,
      deal_hygiene: [],
      sequence_guard: [],
    }),
  "sales.campaigns_health": (_, { answer }) =>
    answer({
      campaigns: [],
      trajectory: [],
      deliverability: {
        domain: null,
        health_score_pct: null,
        total_sent: 0,
        total_bounced: 0,
        bounce_rate_pct: null,
        blocked_bounces: 0,
        spf: "not_checked",
        dkim: "not_checked",
        dmarc: "not_checked",
        inboxes: [],
      },
    }),
};
