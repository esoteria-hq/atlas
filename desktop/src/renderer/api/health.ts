// What needs fixing most: the top bar's health line reads it (TopBar.tsx `BarLine`).
import { type Query, useQuery } from "@tanstack/react-query";
import type { ModelProblemKind } from "../../contract/generated";
import { useConnectorsApi } from "./engine-connectors";
import { followed } from "./followed-pages";
import { useReachNow } from "../store/reach";

/** What broke when Atlas's AI model can't run: its message, recovery action, and reset time. */
export interface ModelHealthAlert {
  kind: "model";
  /** What broke: "Your free week's AI allowance is used up". */
  text: string;
  /** What it means or what to do. */
  detail: string;
  /** How many more need fixing besides it. */
  others: number;
  /** Recovery action offered on the banner: start a plan, open Settings › Models, or none. */
  action: "start_plan" | "open_model" | null;
  /** What class of model blocker stopped Atlas. */
  modelKind: ModelProblemKind | null;
  /** Unix seconds when a usage limit resets, when known (`modelKind === "plan_limit"`). */
  resetsAt: number | null;
}

/** What broke when a connected app's sign-in stopped: Reconnect opens its window. */
interface ConnectionHealthAlert {
  kind: "connection";
  /** What broke: "Atlas lost access to your Google mail". */
  text: string;
  /** What it means or what to do. */
  detail: string;
  /** How many more need fixing besides it. */
  others: number;
  /** The connector whose sign-in stopped: Reconnect opens it. */
  connector: string | null;
  /** The app whose connection stopped, by its name ("Slack"). */
  app?: string;
  /** As whom that connection worked ("dana@northwind.io in Northwind"): said in the line's
   * title and description, not drawn. */
  account?: string | null;
}

/** What broke when a Self-hosted Atlas's own Chrome can't start. */
interface BrowserHealthAlert {
  kind: "browser";
  /** What broke: "Atlas can't browse here: ...". */
  text: string;
  /** What it means or what to do. */
  detail: string;
  /** How many more need fixing besides it. */
  others: number;
  /** The command that fixes it, for the user to run on this computer: the line's key copies it. */
  command?: string;
}

/** The one thing most in need of fixing, in the user's words. */
export type HealthAlert = ModelHealthAlert | ConnectionHealthAlert | BrowserHealthAlert;

/** The health line's read, for what fixes it to read again. */
export const HEALTH_KEY = ["health"] as const;

const MODEL_OFF_EVERY_MS = 60_000;

export function useHealth() {
  const connectors = useConnectorsApi();
  const open = useReachNow() === "open";
  return useQuery({
    queryKey: HEALTH_KEY,
    queryFn: () => connectors.health(),
    enabled: open,
    ...followed(["connections", "model", "browser"], ({ state }: Query<HealthAlert | null>) =>
      state.data?.kind === "model" ? MODEL_OFF_EVERY_MS : false,
    ),
    refetchOnWindowFocus: "always",
  });
}

/**
 * Atlas's model can't be called for anyone: every invitation that needs the model keys on this
 * alone.
 */
export function useModelOff(): boolean {
  return useHealth().data?.kind === "model";
}
