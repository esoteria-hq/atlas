import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { CodingJobCard } from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { projects } from "./model";

export const active = (job: CodingJobCard) =>
  job.state === "working" ||
  job.state === "waiting" ||
  job.state === "starting";

export function stateOf(job: CodingJobCard) {
  if (active(job)) return "Working";
  switch (job.pull_request?.state) {
    case "draft":
    case "open":
      return "Ready for review";
    case "merged":
      return "Accepted";
    case "closed":
      return "Set aside";
  }
  return job.state === "failed"
    ? "Couldn’t finish"
    : job.state === "stopped"
      ? "Stopped"
      : job.state === "done"
        ? "Completed"
        : "Status unavailable";
}
export const jobKey = ["documents", "coding-jobs"];
export function useProjects() {
  const { engine, online } = useAtlas();
  const client = useQueryClient();
  useEffect(
    () =>
      engine.on(
        "coding_job.card",
        () => void client.invalidateQueries({ queryKey: jobKey }),
      ),
    [engine, client],
  );
  const read = useQuery({
    queryKey: jobKey,
    enabled: online,
    queryFn: async () =>
      (await engine.request("coding_job.list", { limit: 200 })).cards,
    refetchInterval: (query) => (query.state.data?.some(active) ? 7000 : false),
  });
  return { read, sites: projects(read.data ?? []) };
}
