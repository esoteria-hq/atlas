// Initial-discovery coverage and actual visible result cards use the normal engine boundary.
import { useEffect, useRef } from "react";
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type { DiscoveryStatus } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";
import { useReachNow } from "../store/reach";

export const FIRST_DISCOVERY = ["first-discovery"];
const KEY = FIRST_DISCOVERY;

const TERMINAL_DISCOVERY = new Set<DiscoveryStatus["state"]>([
  "excluded",
  "empty",
  "ready",
  "partial",
  "paused",
]);

/** How far the first discovery has got, kept so Home opens with its line (`discoveryWords`). */
export const firstDiscoveryQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: KEY,
    queryFn: () => engine.request("discovery.status", {}),
    ...kept,
    refetchInterval: (query) => {
      const state = query.state.data?.state;
      if (!state || TERMINAL_DISCOVERY.has(state)) return false;
      return state === "investigating" ? 2000 : 30_000;
    },
  });

export function useFirstDiscovery() {
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(() => {
    const offState = engine.onState((state) => {
      if (state === "open") void queries.invalidateQueries({ queryKey: KEY });
    });
    const offConnections = engine.onProfileEvent("connections.changed", () => {
      void queries.invalidateQueries({ queryKey: KEY });
    });
    return () => {
      offState();
      offConnections();
    };
  }, [engine, queries]);
  const open = useReachNow() === "open";
  return useQuery({ ...firstDiscoveryQuery(engine), enabled: open });
}

export function discoveryWords(state: DiscoveryStatus | undefined): string | null {
  if (!state || state.state === "excluded") return null;
  switch (state.state) {
    case "waiting":
      return "Connect your email and Atlas starts looking.";
    case "investigating":
      return "Atlas is reading your recent conversations.";
    case "ready":
      return (state.findings ?? []).some((finding) => finding.seen_at === null)
        ? "Atlas found work in your recent conversations."
        : null;
    case "empty":
      return null;
    case "partial":
      return "Atlas read some of your mail. The rest isn't available yet.";
    case "retry":
      return "Atlas couldn't finish reading your mail. It tries again when mail is available.";
    case "paused":
      return "Reading your recent conversations is paused.";
  }
}

export function useDiscoveryVisibility<T extends HTMLElement = HTMLDivElement>(
  taskId: string | null,
) {
  const element = useRef<T | null>(null);
  const state = useFirstDiscovery().data;
  const engine = useEngine();
  const recorded = useRef(new Set<string>());
  const eligible = !!taskId && !!state?.findings?.some((f) => f.task_id === taskId && !f.seen_at);
  useEffect(() => {
    const node = element.current;
    if (!node || !eligible || !taskId || !globalThis.IntersectionObserver) return;
    let intersecting = false;
    const record = () => {
      if (!intersecting || document.visibilityState !== "visible" || recorded.current.has(taskId))
        return;
      recorded.current.add(taskId);
      void engine.once("discovery.seen", { task_id: taskId }).catch(() => {
        recorded.current.delete(taskId);
      });
    };
    const observer = new IntersectionObserver(
      (entries) => {
        intersecting = entries.some((entry) => entry.isIntersecting);
        record();
      },
      { threshold: 0.1 },
    );
    observer.observe(node);
    document.addEventListener("visibilitychange", record);
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", record);
    };
  }, [engine, taskId, eligible]);
  return element;
}
