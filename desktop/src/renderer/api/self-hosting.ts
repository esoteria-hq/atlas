// What main knows of setting Atlas up on this computer: whether each plan's program is here and
// signed in.
import { queryOptions } from "@tanstack/react-query";
import type { AtlasBridge } from "../../preload/bridge";
import type { PlanName } from "../../shared/self-hosting";

export function selfHosting(): NonNullable<AtlasBridge["selfHosting"]> {
  const bridge = window.atlas.selfHosting;
  if (!bridge) throw new Error("Setting Atlas up here needs the desktop app.");
  return bridge;
}

export const planKey = (name: PlanName) => ["self-hosting", "plan", name] as const;

export const planQuery = (name: PlanName) =>
  queryOptions({ queryKey: planKey(name), queryFn: () => selfHosting().plan(name) });
