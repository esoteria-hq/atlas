// Default fake-engine handlers for #22 Routine Resilience and #23 Network Security RPCs.
import type { RpcMethod } from "../../src/contract/generated";
import type { Handler } from "./fake-approval-cards-engine";

export type NetworkResilienceMethod = Extract<
  RpcMethod,
  | "network.tailscale_state"
  | "network.tailscale_save"
  | "network.tailscale_set_default"
  | "network.tailscale_remove"
  | "network.ca_list"
  | "network.ca_add"
  | "network.ca_remove"
  | "routine.preflight"
  | "routine.resilience_status"
  | "routine.self_delete"
>;

export const networkResilienceHandlers: { [M in NetworkResilienceMethod]: Handler<M> } = {
  "network.tailscale_state": (_params, { answer }) =>
    answer({ accounts: [], default_account_id: null }),
  "network.tailscale_save": (_params, { answer }) =>
    answer({ accounts: [], default_account_id: null }),
  "network.tailscale_set_default": (_params, { answer }) =>
    answer({ accounts: [], default_account_id: null }),
  "network.tailscale_remove": (_params, { answer }) =>
    answer({ accounts: [], default_account_id: null }),
  "network.ca_list": (_params, { answer }) =>
    answer({ certs: [], max_certs: 2, bundle_active: false }),
  "network.ca_add": (_params, { answer }) =>
    answer({ certs: [], max_certs: 2, bundle_active: false }),
  "network.ca_remove": (_params, { answer }) =>
    answer({ certs: [], max_certs: 2, bundle_active: false }),
  "routine.preflight": (_params, { answer }) =>
    answer({
      ready: true,
      blockers: [],
      missing_connectors: [],
      needs_local_device: false,
      warnings: [],
    }),
  "routine.resilience_status": ({ routine_id }, { answer }) =>
    answer({
      routine_id,
      auto_pause_recommended: false,
      needs_reconnect: false,
      active_sources: [],
      isolated_sources: [],
      sources: [],
    }),
  "routine.self_delete": ({ routine_id, reason }, { answer }) =>
    answer({
      routine_id,
      deleted: true,
      already_deleted: false,
      reason: reason ?? "",
      deleted_at: 0,
    }),
};
