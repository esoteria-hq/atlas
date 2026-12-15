// Live per-session 14-day shopping cart state synchronized via cart.changed profile events.
import { skipToken, useQuery, useQueryClient } from "@tanstack/react-query";
import { use, useEffect } from "react";
import type { CartCheckoutResult, CartListResult, CartStoreGroup } from "../../contract/generated";
import { commerceApi } from "../api/engine-commerce";
import { EngineContext } from "../api/engine-context";

export const cartQueryKey = (sessionId: string | null) => ["cart", sessionId] as const;

const emptyCart = (sessionId: string | null): CartListResult => ({
  session_id: sessionId ?? "",
  total_count: 0,
  groups: [],
});

export interface SessionCartState {
  cart: CartListResult;
  totalCount: number;
  groups: CartStoreGroup[];
  loading: boolean;
  error: unknown;
  refresh: () => void;
  updateItem: (itemId: string, quantity: number) => Promise<CartListResult>;
  removeItem: (itemId: string) => Promise<CartListResult>;
  clearCart: (storeDomain?: string) => Promise<CartListResult>;
  checkoutStore: (storeDomain: string, cancel?: boolean) => Promise<CartCheckoutResult>;
}

/** Subscribes to cart.changed profile events and fetches initial cart.list for one session. */
export function useSessionCart(sessionId: string | null): SessionCartState {
  const engine = use(EngineContext);
  const queries = useQueryClient();
  const api = engine ? commerceApi.of(engine) : null;
  const queryFn = api && sessionId ? () => api.listCart(sessionId) : skipToken;
  const read = useQuery({
    queryKey: cartQueryKey(sessionId),
    queryFn,
  });

  useEffect(() => {
    if (!engine || !sessionId) return;
    const stopChanged = engine.onProfileEvent("cart.changed", ({ payload: { cart } }) => {
      if (cart.session_id === sessionId) {
        queries.setQueryData<CartListResult>(cartQueryKey(sessionId), cart);
      }
    });
    const stopState = engine.onState((state) => {
      if (state === "open") {
        void queries.invalidateQueries({ queryKey: cartQueryKey(sessionId) });
      }
    });
    const stopLanded = engine.onLanded(() => {
      void queries.invalidateQueries({ queryKey: cartQueryKey(sessionId) });
    });
    return () => {
      stopChanged();
      stopState();
      stopLanded();
    };
  }, [engine, queries, sessionId]);

  const cart = read.data ?? emptyCart(sessionId);

  const applyCart = (next: CartListResult) => {
    if (sessionId) queries.setQueryData<CartListResult>(cartQueryKey(sessionId), next);
    return next;
  };

  return {
    cart,
    totalCount: cart.total_count,
    groups: cart.groups,
    loading: Boolean(api && sessionId && read.isPending),
    error: read.error ?? null,
    refresh: () => void read.refetch(),
    updateItem: async (itemId, quantity) => {
      if (!api) throw new Error("Engine connection is not ready.");
      return applyCart(await api.updateCartItem({ item_id: itemId, quantity }));
    },
    removeItem: async (itemId) => {
      if (!api) throw new Error("Engine connection is not ready.");
      return applyCart(await api.removeCartItem({ item_id: itemId }));
    },
    clearCart: async (storeDomain) => {
      if (!api || !sessionId) throw new Error("No active chat session.");
      return applyCart(
        await api.clearCart({
          session_id: sessionId,
          ...(storeDomain ? { store_domain: storeDomain } : {}),
        }),
      );
    },
    checkoutStore: async (storeDomain, cancel = false) => {
      if (!api || !sessionId) throw new Error("No active chat session.");
      const result = await api.checkoutCart({
        session_id: sessionId,
        store_domain: storeDomain,
        cancel,
      });
      applyCart(result.cart);
      return result;
    },
  };
}
