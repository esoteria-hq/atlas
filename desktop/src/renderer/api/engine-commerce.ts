// Typed RPC callers for shopping cart, commerce watches, and checkout wallet switching.
import { use } from "react";
import type {
  ApprovalSelectWalletParams,
  ApprovalSelectWalletResult,
  CartAddParams,
  CartCheckoutParams,
  CartCheckoutResult,
  CartClearParams,
  CartListResult,
  CartRemoveParams,
  CartUpdateParams,
  WatchCreateParams,
  WatchView,
} from "../../contract/generated";
import { answerOf, type EngineClient } from "../../shared/engine-client";
import { defineEngineApi, useEngineApi } from "./engine-api";
import { EngineContext } from "./engine-context";

export interface CommerceApi {
  listCart(sessionId: string): Promise<CartListResult>;
  addToCart(params: CartAddParams): Promise<CartListResult>;
  updateCartItem(params: CartUpdateParams): Promise<CartListResult>;
  removeCartItem(params: CartRemoveParams): Promise<CartListResult>;
  clearCart(params: CartClearParams): Promise<CartListResult>;
  checkoutCart(params: CartCheckoutParams): Promise<CartCheckoutResult>;
  createWatch(params: WatchCreateParams): Promise<WatchView>;
  selectWallet(params: ApprovalSelectWalletParams): Promise<ApprovalSelectWalletResult>;
}

export function commerceSources(engine: EngineClient): CommerceApi {
  return {
    listCart: (sessionId) => engine.request("cart.list", { session_id: sessionId }),
    addToCart: (params) => engine.once("cart.add", params).then(answerOf),
    updateCartItem: (params) => engine.once("cart.update", params).then(answerOf),
    removeCartItem: (params) => engine.once("cart.remove", params).then(answerOf),
    clearCart: (params) => engine.once("cart.clear", params).then(answerOf),
    checkoutCart: (params) => engine.once("cart.checkout", params).then(answerOf),
    createWatch: (params) => engine.once("commerce.watch_create", params).then(answerOf),
    selectWallet: (params) => engine.once("approval.select_wallet", params).then(answerOf),
  };
}

export const commerceApi = defineEngineApi<CommerceApi>("commerce", commerceSources);

export function useCommerceApi(): CommerceApi {
  return useEngineApi(commerceApi);
}

/** Returns null when rendered in isolation without an EngineContext provider. */
export function useOptionalCommerceApi(): CommerceApi | null {
  const engine = use(EngineContext);
  return engine ? commerceApi.of(engine) : null;
}
