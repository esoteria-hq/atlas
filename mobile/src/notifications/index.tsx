import { useEffect, useState } from "react";
import { AppState } from "react-native";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAtlas } from "../runtime";
import { getTimes, day, plan, leads, type Lead } from "./schedule";
import { supported, permission, reconcile } from "./device";

const preference = ["local", "meeting-alerts"];
const progress = ["local", "meeting-alert-status"];
const calendar = ["calendar", "meeting-alerts"];
const key = "meeting-alert-lead";

export function useReminder() {
  const { cache } = useAtlas();
  const client = useQueryClient();
  const { data: lead } = useQuery({
    queryKey: preference,
    enabled: false,
    initialData: () => leads.find((n) => n === Number(cache.get(key))) ?? 0,
  });
  return {
    lead,
    change: (next: Lead) => {
      cache.set(key, next ? String(next) : null);
      client.setQueryData(preference, next);
      if (next) void client.invalidateQueries({ queryKey: calendar });
    },
  };
}

export type Status =
  | "off"
  | "pending"
  | "ready"
  | "denied"
  | "missing"
  | "partial"
  | "failed"
  | "cached";
export function useStatus() {
  return useQuery<Status>({
    queryKey: progress,
    enabled: false,
    initialData: "pending",
  }).data;
}

export function MeetingAlerts() {
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  const { lead } = useReminder();
  const [tick, refresh] = useState(0);
  const enabled = supported && lead > 0;
  const read = useQuery({
    queryKey: calendar,
    enabled: enabled && online,
    meta: { cache: true },
    queryFn: async () => {
      const at = Date.now();
      const list = await engine.request("calendar.list", {
        start: new Date(at).toISOString(),
        end: new Date(at + day).toISOString(),
      });
      return {
        at,
        connected: list.calendar === "connected",
        incomplete: !!(list.incomplete || list.calendar_problem),
        times: getTimes(list.meetings),
      };
    },
    refetchInterval: 60 * 60 * 1000,
  });
  useEffect(() => {
    if (!supported) return;
    return () => {
      void reconcile([]).catch(() => {});
    };
  }, []);
  useEffect(() => {
    if (!enabled) return;
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") {
        refresh((t) => t + 1);
        void client.invalidateQueries({ queryKey: calendar });
      }
    });
    const expires = read.data ? read.data.at + day - Date.now() : 0;
    const timer =
      expires > 0
        ? setTimeout(() => refresh((t) => t + 1), expires)
        : undefined;
    return () => {
      sub.remove();
      clearTimeout(timer);
    };
  }, [enabled, client, read.data]);
  useEffect(() => {
    if (!supported) return;
    let active = true;
    const report = (status: Status) => {
      if (active) client.setQueryData(progress, status);
    };
    const sync = async () => {
      const allowed = enabled && (await permission(false));
      if (!active) return;
      const item = read.data;
      const now = Date.now();
      const fresh = item && item.at <= now && now - item.at < day;
      const times =
        allowed && fresh && item.connected
          ? plan(item.times, lead, item.at, now)
          : [];
      await reconcile(times);
      if (!enabled) report("off");
      else if (!allowed) report("denied");
      else if (!fresh) report(online && !read.isError ? "pending" : "failed");
      else if (!item.connected) report("missing");
      else if (item.incomplete) report("partial");
      else report(read.isError || !online ? "cached" : "ready");
    };
    void sync().catch(() => report("failed"));
    return () => {
      active = false;
    };
  }, [client, enabled, lead, tick, read.data, read.isError, online]);
  return null;
}
