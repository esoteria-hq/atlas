// Typed /ws RPC callers for live shipment deliveries, commerce watches, and monthly savings.
import type {
  CommerceListParams,
  CommerceListResult,
  DeliveryUpsertParams,
  DeliveryUpsertResult,
  WatchDeleteParams,
  WatchDeleteResult,
  WatchToggleParams,
  WatchToggleResult,
} from "../../contract/generated";
import type { AlreadyDone, EngineClient } from "../../shared/engine-client";

export function listCommerceTracking(
  engine: EngineClient,
  params: CommerceListParams = {},
): Promise<CommerceListResult> {
  return engine.request("commerce.list", params);
}

export function toggleCommerceWatch(
  engine: EngineClient,
  params: Omit<WatchToggleParams, "request_key">,
): Promise<WatchToggleResult | AlreadyDone> {
  return engine.once("commerce.watch_toggle", params);
}

export function deleteCommerceWatch(
  engine: EngineClient,
  params: Omit<WatchDeleteParams, "request_key">,
): Promise<WatchDeleteResult | AlreadyDone> {
  return engine.once("commerce.watch_delete", params);
}

export function upsertCommerceDelivery(
  engine: EngineClient,
  params: Omit<DeliveryUpsertParams, "request_key">,
): Promise<DeliveryUpsertResult | AlreadyDone> {
  return engine.once("commerce.delivery_upsert", params);
}
