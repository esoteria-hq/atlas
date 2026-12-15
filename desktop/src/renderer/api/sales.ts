// Sales command center analytics (`sales.summary`) and campaign/deliverability health
// (`sales.campaigns_health`) over `/ws`.
import { useQuery } from "@tanstack/react-query";
import type { SalesCampaignsHealth, SalesSummary } from "../../contract/generated";
import { useEngine } from "./engine-context";

/** Live Sales pipeline rollup: KPIs, funnel, deal mix, velocity, enrichment, hygiene, and
 * sequence guard. */
export function useSalesSummary(asked: boolean) {
  const engine = useEngine();
  return useQuery({
    queryKey: ["sales-summary"] as const,
    queryFn: (): Promise<SalesSummary> => engine.request("sales.summary", {}),
    enabled: asked,
    staleTime: 30_000,
    retry: false,
  });
}

/** Campaign reply rates, 7-day rolling reply trajectory, and domain deliverability health. */
export function useSalesCampaignsHealth(asked: boolean) {
  const engine = useEngine();
  return useQuery({
    queryKey: ["sales-campaigns-health"] as const,
    queryFn: (): Promise<SalesCampaignsHealth> =>
      engine.request("sales.campaigns_health", { check_dns: true }),
    enabled: asked,
    staleTime: 60_000,
    retry: false,
  });
}
