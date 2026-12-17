// Default fake-engine handlers for #22 Routine Resilience, #23 Network Security, and #15 Sync RPCs.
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
  | "sync.state"
  | "sync.mark_read"
  | "sync.set_pin"
  | "sync.set_reconnect_alerts"
>;

const EMPTY_SYNC = {
  seen_baseline: null,
  seen_cursors: {},
  pinned_sessions: [],
  pinned_library: [],
  reconnect_alert_channel: "none" as const,
  reconnect_alert_target: null,
};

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
  "sync.state": (_params, { answer }) => answer(EMPTY_SYNC),
  "sync.mark_read": ({ session_id, seen_at, baseline }, { answer }) =>
    answer({
      ...EMPTY_SYNC,
      seen_baseline: baseline ?? null,
      seen_cursors: { [session_id]: seen_at },
    }),
  "sync.set_pin": ({ kind, item_id, pinned }, { answer }) =>
    answer({
      ...EMPTY_SYNC,
      pinned_sessions: kind === "session" && pinned ? [item_id] : [],
      pinned_library: kind === "library" && pinned ? [item_id] : [],
    }),
  "sync.set_reconnect_alerts": ({ channel, target }, { answer }) =>
    answer({
      ...EMPTY_SYNC,
      reconnect_alert_channel: channel,
      reconnect_alert_target: target ?? null,
    }),
};
