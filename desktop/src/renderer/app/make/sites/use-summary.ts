// What a finished job said of its app, read once the app is near.
import { useQuery } from "@tanstack/react-query";
import { useEngine } from "../../../api/engine-context";

/**
 * The newest finished job's summary: `undefined` while unread, `null` with none or a failed read.
 */
export function useSummary(jobId: string | null, near: boolean): string | null | undefined {
  const engine = useEngine();
  const read = useQuery({
    queryKey: ["coding-job-work", jobId],
    enabled: near && jobId !== null,
    queryFn: () => engine.request("coding_job.work", { job_id: jobId ?? "" }),
    retry: false,
    staleTime: Infinity,
  });
  if (jobId === null) return null;
  if (read.isPending) return undefined;
  const summary = read.data?.summary?.trim();
  return summary ? summary : null;
}
