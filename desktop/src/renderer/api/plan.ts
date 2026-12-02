// The Account as the gateway answers it (window.atlas.account; atlas/api/contracts/account.py,
// plan.py, billing.py): its Plan, read for the Plan's screen, the payment banner and Settings,
// again every few minutes and whenever the window looks at it again; who it is and its Devices;
// and what Stripe holds for Settings' Billing. Null where no gateway answers (development).
import { useQuery } from "@tanstack/react-query";
import type { AccountView, BillingView, PlanView } from "../../contract/generated";

const AGAIN_MS = 5 * 60_000;

export function usePlan() {
  return useQuery<PlanView | null>({
    queryKey: ["plan"],
    queryFn: () => window.atlas.account.plan(),
    refetchInterval: AGAIN_MS,
    staleTime: 30_000,
  });
}

/** Who the Account is, its Devices, and where the Mac app is once one is published. */
export function useAccountView() {
  return useQuery<AccountView | null>({
    queryKey: ACCOUNT_KEY,
    queryFn: () => window.atlas.account.get(),
  });
}

export const ACCOUNT_KEY = ["account"] as const;

/** The card and newest invoices Stripe holds, read when Billing is looked at. */
export function useBilling() {
  return useQuery<BillingView | null>({
    queryKey: ["billing"],
    queryFn: () => window.atlas.account.billing(),
    staleTime: 30_000,
  });
}

/** A Unix time as the rep reads a date, as the Plan's pages and emails say it: "17 October 2026". */
export function dayOf(at: number): string {
  return new Date(at * 1000).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}
