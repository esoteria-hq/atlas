import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAtlas } from "../runtime";

export function useRoutines() {
  const { engine, online } = useAtlas();
  return useQuery({
    queryKey: ["routines", "all"],
    enabled: online,
    queryFn: () =>
      engine.request("routine.list", {
        include_deleted: true,
        run_results: false,
        run_words: "start",
      }),
    refetchInterval: ({ state }) =>
      online &&
      state.data?.routines.some((r) =>
        r.runs?.some((t) => t.status === "running" || t.status === "ready"),
      )
        ? 4000
        : false,
  });
}
export function useRefresh() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: ["routines"] });
}
export function useIdeas() {
  const { engine, online } = useAtlas();
  return useQuery({
    queryKey: ["routines", "templates"],
    enabled: online,
    queryFn: () => engine.request("routine.templates", {}),
  });
}
export function useSuggestions() {
  const { engine, online } = useAtlas();
  return useQuery({
    queryKey: ["routines", "suggestions"],
    enabled: online,
    queryFn: () => engine.request("routine.suggestions", {}),
  });
}
