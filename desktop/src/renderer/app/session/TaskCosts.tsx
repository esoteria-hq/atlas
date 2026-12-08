// Model usage and infrastructure estimates remain separate in the task's spending view.
import { useQuery } from "@tanstack/react-query";
import { useEngine } from "../../api/engine-context";
import { ReadFailed } from "../../components/page";

export function TaskCosts({ taskId }: { taskId: string }) {
  const engine = useEngine();
  const costs = useQuery({
    queryKey: ["task-costs", taskId],
    queryFn: () => engine.request("cost.read", { task_id: taskId }),
    refetchInterval: (query) => (query.state.status === "error" ? false : 10000),
  });
  if (!costs.data)
    return costs.isError ? (
      <ReadFailed
        what="the spending details"
        onRetry={() => void costs.refetch()}
        busy={costs.isFetching}
      />
    ) : null;
  const value = costs.data;
  return (
    <details className="group text-ink-2">
      <summary className="cursor-pointer text-ink-3 marker:text-ink-4 hover:text-ink">
        Spending details
      </summary>
      <dl>
        <dt>Recorded model usage</dt>
        <dd>${value.model_billed_usd.toFixed(4)}</dd>
        <dt>Tokens</dt>
        <dd>
          {(value.input_tokens ?? 0).toLocaleString("en-US")} in ·{" "}
          {(value.cached_tokens ?? 0).toLocaleString("en-US")} cached ·{" "}
          {(value.output_tokens ?? 0).toLocaleString("en-US")} out
          {(value.reasoning_tokens ?? 0) > 0
            ? ` · ${(value.reasoning_tokens ?? 0).toLocaleString("en-US")} reasoning`
            : ""}
        </dd>
        <dt>Paid tool estimate</dt>
        <dd>${value.paid_tools_estimated_usd.toFixed(4)}</dd>
        <dt>Computer runtime estimate</dt>
        <dd>${value.computer_estimated_usd.toFixed(4)}</dd>
        <dt>Reserved or unconfirmed</dt>
        <dd>${value.reserved_or_uncertain_usd.toFixed(4)}</dd>
      </dl>
      {(value.research_usage ?? []).map((usage) => (
        <p key={`${usage.provider}:${usage.rate_date}`}>
          {usage.provider}: {usage.provider_units} provider units; {usage.reserved_units} reserved
          or unconfirmed units. Estimated ${usage.estimated_usd.toFixed(4)} at rates dated{" "}
          {usage.rate_date}.
        </p>
      ))}
      {value.infrastructure_uncertain && <p>Some infrastructure usage is uncertain.</p>}
      {!value.pricing_configured && (
        <p>Computer pricing needs configuration before paid computer work.</p>
      )}
      <p>
        Shared fixed infrastructure estimates per month: storage $
        {value.storage_month_estimated_usd?.toFixed(2) ?? "unavailable"}; server $
        {value.server_month_estimated_usd?.toFixed(2) ?? "unavailable"}. These are separate from
        this task's recorded usage.
      </p>
    </details>
  );
}
