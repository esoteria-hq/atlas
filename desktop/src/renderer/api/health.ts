// What needs fixing most: the top bar's health line reads it (TopBar.tsx `BarLine`).
import { type Query, useQuery } from "@tanstack/react-query";
import { followed } from "./followed-pages";
import { type HealthAlert, useSources } from "./sources";

/** The health line's read, for what fixes it to read again. */
export const HEALTH_KEY = ["health"] as const;

/** How often the read is made again while the model is off, from an engine that doesn't name the
 * model page: it tries the model again every 60 s (`model_holds.TRY_EVERY`), so the line clears
 * within a minute of it working (R31). */
const MODEL_OFF_EVERY_MS = 60_000;

export function useHealth() {
  const sources = useSources();
  return useQuery({
    queryKey: HEALTH_KEY,
    queryFn: () => sources.health(),
    // Read again when the engine names the connections, the model or Atlas's Chrome changed
    // (followed pages), not on every page the top bar is drawn on (merge B1); an engine that names
    // them all needs no timer.
    ...followed(["connections", "model", "browser"], ({ state }: Query<HealthAlert | null>) =>
      state.data?.kind === "model" ? MODEL_OFF_EVERY_MS : false,
    ),
    // Fresh (R31): read again when the window regains focus. A failed reply reads it again too
    // (MainWindow).
    refetchOnWindowFocus: "always",
  });
}

/** R31's one flag: Atlas's model can't be called for anyone. Every invitation that needs the model
 * to answer keys on this and on nothing else (never on a chat's error words). */
export function useModelOff(): boolean {
  return useHealth().data?.kind === "model";
}
