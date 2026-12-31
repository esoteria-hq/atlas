// Observation setup and health are independent of a connected account's sign-in state.
import { useQuery } from "@tanstack/react-query";
import type { SourceState } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { ReadFailed } from "../../components/page";

const states: Record<SourceState, string> = {
  needs_setup: "Needs setup",
  monitoring: "Monitoring",
  paused: "Paused",
  interrupted: "Interrupted",
  unavailable: "Unavailable",
  none: "On demand",
};

export function SourceMonitoring({
  connectionId,
  quiet = false,
}: {
  connectionId: string;
  /** One of a list, where a read that failed would say so once a row. */
  quiet?: boolean;
}) {
  const engine = useEngine();
  const read = useQuery({
    queryKey: ["source-health"],
    queryFn: () => engine.request("source.list", {}),
    refetchInterval: (query) => (query.state.status === "error" ? false : 15000),
  });
  const sources =
    read.data?.connections.filter((source) => source.connection_id === connectionId) ?? [];
  if (read.isError && quiet) return null;
  if (read.isError)
    return (
      <ReadFailed
        what="the monitoring"
        onRetry={() => void read.refetch()}
        busy={read.isFetching}
      />
    );
  if (!sources.length) return null;
  return (
    <section aria-label="Monitoring" className="flex flex-col gap-2 text-meta">
      <h3 className="m-0 text-body font-medium">Monitoring</h3>
      <div className="flex flex-col rounded-paper-2 shadow-(--shadow-card) [&>*+*]:border-t [&>*+*]:border-hair-2">
        {sources.map((source) => (
          <div key={source.product} className="px-4 py-3">
            <p className="m-0 font-medium">
              {source.product} · {states[source.state]}
            </p>
            <p className="m-0 text-ink-3">{source.reason}</p>
            {(source.pending ?? 0) > 0 && (
              <p className="m-0">{source.pending} changes waiting for investigation.</p>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
