// Cross-device sync RPCs and profile events over EngineClient.
import type {
  NotificationDismissedPayload,
  ReconnectAlertChannel,
  SyncMarkReadParams,
  SyncSetPinParams,
  SyncSetReconnectAlertsParams,
  SyncStateResult,
} from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";

export type { ReconnectAlertChannel };

export interface SyncState {
  seen_baseline: number | null;
  seen_cursors: Record<string, number>;
  pinned_sessions: string[];
  pinned_library: string[];
  reconnect_alert_channel: ReconnectAlertChannel;
  reconnect_alert_target: string | null;
}

interface SyncChangedEvent {
  state: SyncState;
  source_device_id?: string | null;
}

interface NotificationDismissedEvent {
  notification_ids: string[];
  session_ids: string[];
  card_ids: string[];
  execution_ids: string[];
  reason: NotificationDismissedPayload["reason"];
}

function normalizeSyncState(raw: SyncStateResult): SyncState {
  return {
    seen_baseline: raw.seen_baseline ?? null,
    seen_cursors: { ...raw.seen_cursors },
    pinned_sessions: [...(raw.pinned_sessions ?? [])],
    pinned_library: [...(raw.pinned_library ?? [])],
    reconnect_alert_channel: raw.reconnect_alert_channel,
    reconnect_alert_target: raw.reconnect_alert_target ?? null,
  };
}

function normalizeDismissed(raw: NotificationDismissedPayload): NotificationDismissedEvent {
  return {
    notification_ids: [...(raw.notification_ids ?? [])],
    session_ids: [...(raw.session_ids ?? [])],
    card_ids: [...(raw.card_ids ?? [])],
    execution_ids: [...(raw.execution_ids ?? [])],
    reason: raw.reason,
  };
}

export async function fetchSyncState(engine: EngineClient): Promise<SyncState> {
  return normalizeSyncState(await engine.request("sync.state", {}));
}

export async function markSyncRead(
  engine: EngineClient,
  params: Omit<SyncMarkReadParams, "request_key">,
): Promise<SyncState | null> {
  const result = await engine.once("sync.mark_read", params);
  return "reconnect_alert_channel" in result ? normalizeSyncState(result) : null;
}

export async function setSyncPin(
  engine: EngineClient,
  params: Omit<SyncSetPinParams, "request_key">,
): Promise<SyncState | null> {
  const result = await engine.once("sync.set_pin", params);
  return "reconnect_alert_channel" in result ? normalizeSyncState(result) : null;
}

export async function setSyncReconnectAlerts(
  engine: EngineClient,
  params: Omit<SyncSetReconnectAlertsParams, "request_key">,
): Promise<SyncState | null> {
  const result = await engine.once("sync.set_reconnect_alerts", params);
  return "reconnect_alert_channel" in result ? normalizeSyncState(result) : null;
}

export function onSyncChanged(
  engine: EngineClient,
  listener: (payload: SyncChangedEvent) => void,
): () => void {
  return engine.onProfileEvent("sync.changed", ({ payload }) => {
    listener({
      state: normalizeSyncState(payload.state),
      source_device_id: payload.source_device_id ?? null,
    });
  });
}

export function onNotificationDismissed(
  engine: EngineClient,
  listener: (payload: NotificationDismissedEvent) => void,
): () => void {
  return engine.onProfileEvent("notification.dismissed", ({ payload }) => {
    listener(normalizeDismissed(payload));
  });
}
