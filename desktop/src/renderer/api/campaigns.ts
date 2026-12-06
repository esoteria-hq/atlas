// The user's campaigns as Sales lists them, kept by the page copy.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { CampaignView } from "../../contract/generated";
import { useEngine } from "./engine-context";
import type { EngineClient } from "../../shared/engine-client";
import { kept } from "./page-copy";

export const CAMPAIGNS_KEY = ["campaigns"] as const;

export const campaignsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: CAMPAIGNS_KEY,
    queryFn: async (): Promise<CampaignView[]> =>
      (await engine.request("campaign.list", {})).campaigns,
    ...kept,
    refetchOnWindowFocus: true,
  });

export function useCampaigns() {
  return useQuery(campaignsQuery(useEngine()));
}

/** A campaign is finished once its status says it is done, stopped, cancelled or complete. */
export const finished = (campaign: Pick<CampaignView, "status">) =>
  /done|stopped|cancel|complete/.test(campaign.status);

/** Under way: started and not finished; a campaign still a draft has not started. */
export const underWay = (campaign: Pick<CampaignView, "status">) =>
  !finished(campaign) && campaign.status !== "draft";
