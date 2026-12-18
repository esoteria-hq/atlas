// Live commerce tracking state: deliveries, price/restock/reorder watches, and monthly savings.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import type { CommerceListResult, DeliveryView, WatchView } from "../../contract/generated";
import { AlreadyDone, reason } from "../../shared/engine-client";
import { useEngine } from "../api/engine-context";
import {
  deleteCommerceWatch,
  listCommerceTracking,
  toggleCommerceWatch,
} from "../api/engine-commerce-tracking";
import { attempt } from "../lib/attempt";

const COMMERCE_TRACKING_KEY = ["commerce-tracking"] as const;

interface CommerceTrackingState {
  deliveries: DeliveryView[];
  watches: WatchView[];
  monthlySavingsMinor: number;
  monthlySavingsDisplay: string;
  loading: boolean;
  pendingIds: readonly string[];
  problem: string | null;
  toggleWatch: (watchId: string, active: boolean) => Promise<boolean>;
  deleteWatch: (watchId: string) => Promise<boolean>;
}

export function useCommerceTracking(sessionId = ""): CommerceTrackingState {
  const engine = useEngine();
  const queries = useQueryClient();
  const queryKey = [...COMMERCE_TRACKING_KEY, sessionId] as const;
  const [pendingIds, setPendingIds] = useState<readonly string[]>([]);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    const offChanged = engine.onProfileEvent("commerce.changed", ({ payload }) => {
      if (sessionId) {
        void queries.invalidateQueries({ queryKey: COMMERCE_TRACKING_KEY });
      } else {
        queries.setQueryData([...COMMERCE_TRACKING_KEY, sessionId], payload.state);
      }
    });
    const offState = engine.onState((state) => {
      if (state === "open") {
        void queries.invalidateQueries({ queryKey: COMMERCE_TRACKING_KEY });
      }
    });
    return () => {
      offChanged();
      offState();
    };
  }, [engine, queries, sessionId]);

  const read = useQuery({
    queryKey,
    queryFn: () => listCommerceTracking(engine, sessionId ? { session_id: sessionId } : {}),
    retry: false,
  });

  const toggleWatch = async (watchId: string, active: boolean): Promise<boolean> => {
    setProblem(null);
    setPendingIds((ids) => (ids.includes(watchId) ? ids : [...ids, watchId]));
    const result = await attempt(toggleCommerceWatch(engine, { watch_id: watchId, active }));
    setPendingIds((ids) => ids.filter((id) => id !== watchId));
    if (!result.ok) {
      setProblem(reason(result.error));
      return false;
    }
    if (result.value instanceof AlreadyDone) {
      await queries.invalidateQueries({ queryKey: COMMERCE_TRACKING_KEY });
      return true;
    }
    const updated = result.value.watch;
    queries.setQueryData<CommerceListResult>(queryKey, (prev) =>
      prev
        ? {
            ...prev,
            watches: prev.watches.map((watch) => (watch.id === updated.id ? updated : watch)),
          }
        : prev,
    );
    return true;
  };

  const deleteWatch = async (watchId: string): Promise<boolean> => {
    setProblem(null);
    setPendingIds((ids) => (ids.includes(watchId) ? ids : [...ids, watchId]));
    const result = await attempt(deleteCommerceWatch(engine, { watch_id: watchId }));
    setPendingIds((ids) => ids.filter((id) => id !== watchId));
    if (!result.ok) {
      setProblem(reason(result.error));
      return false;
    }
    if (result.value instanceof AlreadyDone) {
      await queries.invalidateQueries({ queryKey: COMMERCE_TRACKING_KEY });
      return true;
    }
    const deletedId = result.value.deleted;
    queries.setQueryData<CommerceListResult>(queryKey, (prev) =>
      prev
        ? {
            ...prev,
            watches: prev.watches.filter((watch) => watch.id !== deletedId),
          }
        : prev,
    );
    return true;
  };

  return {
    deliveries: read.data?.deliveries ?? [],
    watches: read.data?.watches ?? [],
    monthlySavingsMinor: read.data?.monthly_savings_minor ?? 0,
    monthlySavingsDisplay: read.data?.monthly_savings_display ?? "$0.00",
    loading: read.isPending,
    pendingIds,
    problem,
    toggleWatch,
    deleteWatch,
  };
}
