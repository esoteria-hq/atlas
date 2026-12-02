// What main knows of setting Atlas up on this computer, read as queries: whether the user signed in
// with Esoteria here before choosing where Atlas works, and whether each plan's program (Claude
// Code, Codex) is on this computer and signed in. Main's, not the server's, so not in the source
// map; window.atlas.selfHosting is absent in the website, which never asks.
import { queryOptions } from "@tanstack/react-query";
import type { AtlasBridge } from "../../preload/bridge";
import type { PlanName } from "../../shared/self-hosting";

/** window.atlas.selfHosting, which the screens that ask are only shown where it is. */
export function selfHosting(): NonNullable<AtlasBridge["selfHosting"]> {
  const bridge = window.atlas.selfHosting;
  if (!bridge) throw new Error("Setting Atlas up here needs the desktop app.");
  return bridge;
}

export const esoteriaSignInQuery = () =>
  queryOptions({
    queryKey: ["self-hosting", "esoteria-sign-in"],
    queryFn: () => selfHosting().signedInWithEsoteria(),
  });

export const planKey = (name: PlanName) => ["self-hosting", "plan", name] as const;

export const planQuery = (name: PlanName) =>
  queryOptions({ queryKey: planKey(name), queryFn: () => selfHosting().plan(name) });
