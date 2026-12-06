// What needs fixing most: the top bar's health line reads it (TopBar.tsx `BarLine`).
import { type Query, useQuery } from "@tanstack/react-query";
import { followed } from "./followed-pages";
import { type HealthAlert, useSources } from "./sources";

/** The health line's read, for what fixes it to read again. */
export const HEALTH_KEY = ["health"] as const;

const MODEL_OFF_EVERY_MS = 60_000;

export function useHealth() {
  const sources = useSources();
  return useQuery({
    queryKey: HEALTH_KEY,
    queryFn: () => sources.health(),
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
