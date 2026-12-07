// Sales' campaigns and the lists Atlas fills, as an engine with none of either answers them.
import type { Handler } from "./fake-approval-cards-engine";

type Method = "campaign.list" | "campaign.get" | "prospect_list.list" | "prospect_list.rows";

export const salesListHandlers: { [M in Method]: Handler<M> } = {
  "campaign.list": (_, { answer }) => answer({ campaigns: [] }),
  "campaign.get": (_, { refuse }) => refuse({ code: -32602, message: "No scripted campaign" }),
  "prospect_list.list": (_, { answer }) => answer({ lists: [] }),
  "prospect_list.rows": (_, { refuse }) =>
    refuse({ code: -32602, message: "That list doesn't exist." }),
};
