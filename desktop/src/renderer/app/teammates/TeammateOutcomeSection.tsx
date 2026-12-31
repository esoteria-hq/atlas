// Bento Outcome card inside About <Teammate>: empty-state composer, active metric + trend chart,
// full-tree USD spend and inline budget editor, ROI tasks, and stop/complete actions.
import { useState } from "react";
import type {
  OutcomeBudgetPeriod,
  TeammateOutcomeView,
  TeammateView,
} from "../../../contract/generated";
import {
  useStartTeammateOutcome,
  useStopTeammateOutcome,
  useTeammateOutcome,
  useUpdateOutcomeBudget,
} from "../../api/teammates";
import { CardStatePill } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "../../components/ui/dialog";
import { FIELD_LOOK } from "../../components/ui/field";
import { Segmented } from "../../components/ui/segmented";
import { WorkingDots } from "../../components/working-dots";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import {
  BUDGET_PERIOD_LABEL,
  BUDGET_PERIOD_OPTIONS,
  BUDGET_PRESETS,
  CADENCE_LABEL,
  computeOutcomeProgress,
  computeRecentDelta,
  formatBudgetSummary,
  formatMetricValue,
  formatUsd,
  INVALID_BUDGET_ERROR,
  OUTCOME_STATUS_PILL,
  parsePositiveBudgetUsd,
  TASK_STATUS_LABEL,
} from "./outcome-format";
import { OutcomeTrendChart } from "./OutcomeTrendChart";

const BENTO_CARD =
  "flex flex-col gap-3 rounded-[14px] border border-hair-2 bg-paper-2 p-3.5 shadow-(--shadow-sheet)";

const QUIET_ACTION =
  "rounded-[6px] px-2 py-1 text-faint font-medium text-ink-3 transition-colors hover:bg-paper-3 hover:text-ink";

const STARTER_GOALS: readonly string[] = [
  "Book 15 first meetings this month",
  "Cut CI time under 5 minutes",
  "Close open bugs older than 30 days",
  "Get every PR a first review within a day",
];

const errorText = (error: unknown, fallback: string) =>
  error instanceof Error ? error.message : fallback;

export function TeammateOutcomeSection({
  teammate,
  onClose,
}: {
  teammate: TeammateView;
  onClose?: (() => void) | undefined;
}) {
  const { data, isPending } = useTeammateOutcome(teammate.id);
  const outcome = data?.outcome ?? null;
  const recent = data?.recent ?? [];

  if (isPending && !data) {
    return (
      <section data-bento-card="outcome" className={BENTO_CARD}>
        <div className="flex items-center justify-between gap-2">
          <span className="label">Outcome</span>
        </div>
        <p className="m-0 text-meta text-ink-3">Loading Outcome…</p>
      </section>
    );
  }

  if (!outcome) {
    return <EmptyOutcomeCard teammate={teammate} recent={recent} onClose={onClose} />;
  }

  return <ActiveOutcomeCard outcome={outcome} recent={recent} />;
}

function EmptyOutcomeCard({
  teammate,
  recent,
  onClose,
}: {
  teammate: TeammateView;
  recent: readonly TeammateOutcomeView[];
  onClose?: (() => void) | undefined;
}) {
  const startOutcome = useStartTeammateOutcome();
  const [composing, setComposing] = useState(false);
  const [goal, setGoal] = useState("");

  const submit = async () => {
    const trimmed = goal.trim();
    if (!trimmed || startOutcome.isPending) return;
    const res = await attempt(
      startOutcome.mutateAsync({ teammate_id: teammate.id, goal: trimmed }),
    );
    if (!res.ok) return void toast(errorText(res.error, "Could not start Outcome."));
    setGoal("");
    setComposing(false);
    onClose?.();
  };

  return (
    <section data-bento-card="outcome" className={BENTO_CARD}>
      <div className="flex items-center justify-between gap-2">
        <span className="label">Outcome</span>
        {!composing && (
          <button
            type="button"
            data-raw="row"
            onClick={() => setComposing(true)}
            className={QUIET_ACTION}
          >
            Set an Outcome
          </button>
        )}
      </div>

      {!composing ? (
        <p className="m-0 text-meta leading-[1.5] text-ink-3">
          Give {teammate.name} one measurable goal to track, plan, and work toward.
        </p>
      ) : (
        <div className="flex flex-col gap-2.5">
          <textarea
            data-raw="field"
            rows={3}
            aria-label="Outcome goal"
            value={goal}
            maxLength={4000}
            placeholder={`What measurable goal should ${teammate.name} work toward?`}
            onChange={(event) => setGoal(event.target.value)}
            className={`${FIELD_LOOK} w-full resize-none px-2.5 py-2 text-meta`}
          />
          <div className="flex flex-wrap gap-1.5">
            {STARTER_GOALS.map((starter) => (
              <button
                key={starter}
                type="button"
                data-raw="chip"
                disabled={startOutcome.isPending}
                onClick={() => setGoal(starter)}
                className="rounded-full border border-dashed border-hair px-2.5 py-1 text-[11px] text-ink-3 transition-colors hover:border-ink hover:bg-paper-3 hover:text-ink"
              >
                {starter}
              </button>
            ))}
          </div>
          <div className="flex items-center justify-end gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="quiet"
              disabled={startOutcome.isPending}
              onClick={() => {
                setComposing(false);
                setGoal("");
              }}
            >
              Cancel
            </Button>
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={!goal.trim() || startOutcome.isPending}
              onClick={() => void submit()}
            >
              {startOutcome.isPending ? "Starting…" : "Start in chat"}
            </Button>
          </div>
        </div>
      )}

      {recent.length > 0 && <PastOutcomesList recent={recent} />}
    </section>
  );
}

function ActiveOutcomeCard({
  outcome,
  recent,
}: {
  outcome: TeammateOutcomeView;
  recent: readonly TeammateOutcomeView[];
}) {
  const updateBudget = useUpdateOutcomeBudget();
  const stopOutcome = useStopTeammateOutcome();
  const [editingBudget, setEditingBudget] = useState(false);
  const [budgetPeriod, setBudgetPeriod] = useState<OutcomeBudgetPeriod>(outcome.budget_period);
  const [budgetInput, setBudgetInput] = useState<string>(
    outcome.budget_usd !== null && outcome.budget_usd !== undefined
      ? String(outcome.budget_usd)
      : "15",
  );
  const [budgetError, setBudgetError] = useState<string | null>(null);
  const [confirmStop, setConfirmStop] = useState(false);

  const statusPill = OUTCOME_STATUS_PILL[outcome.status];
  const isWorking = statusPill.tone === "working";
  const isPausedBudget = outcome.status === "paused_budget";
  const currentValue = outcome.latest_value ?? outcome.baseline ?? null;
  const progress = computeOutcomeProgress(
    outcome.baseline,
    outcome.latest_value,
    outcome.target,
    outcome.direction,
  );
  const deltaLabel = computeRecentDelta(outcome.readings, outcome.unit);

  const openBudgetEditor = () => {
    setBudgetError(null);
    setBudgetPeriod(outcome.budget_period);
    setBudgetInput(
      outcome.budget_usd !== null && outcome.budget_usd !== undefined
        ? String(outcome.budget_usd)
        : "15",
    );
    setEditingBudget(true);
  };

  const handlePeriodChange = (next: OutcomeBudgetPeriod) => {
    setBudgetError(null);
    setBudgetPeriod(next);
    if (next !== "none" && parsePositiveBudgetUsd(budgetInput) === null) {
      setBudgetInput("15");
    }
  };

  const saveBudget = async () => {
    setBudgetError(null);
    let parsedUsd: number | null = null;
    if (budgetPeriod !== "none") {
      parsedUsd = parsePositiveBudgetUsd(budgetInput);
      if (parsedUsd === null) {
        setBudgetError(INVALID_BUDGET_ERROR);
        return;
      }
    }
    const res = await attempt(
      updateBudget.mutateAsync({
        outcome_id: outcome.id,
        budget_period: budgetPeriod,
        budget_usd: budgetPeriod === "none" ? null : parsedUsd,
      }),
    );
    if (!res.ok) {
      setBudgetError(errorText(res.error, "Could not update budget."));
      return;
    }
    setEditingBudget(false);
    toast(res.value.resumed ? "Budget updated. Outcome resumed." : "Budget updated.");
  };

  const endOutcome = async (mode: "complete" | "stop") => {
    const res = await attempt(stopOutcome.mutateAsync({ outcome_id: outcome.id, mode }));
    if (!res.ok) {
      return void toast(
        errorText(
          res.error,
          mode === "complete" ? "Could not mark Outcome complete." : "Could not stop Outcome.",
        ),
      );
    }
    setConfirmStop(false);
    toast(mode === "complete" ? "Marked Outcome complete." : "Stopped tracking Outcome.");
  };

  const spend = outcome.spend;
  const spendRatio =
    spend.period !== "none" && spend.limit_usd && spend.limit_usd > 0
      ? Math.max(0, Math.min(100, (spend.period_spent_usd / spend.limit_usd) * 100))
      : null;

  return (
    <section data-bento-card="outcome" data-outcome-status={outcome.status} className={BENTO_CARD}>
      <div className="flex items-center justify-between gap-2">
        <span className="label">Outcome</span>
        <span
          role="status"
          data-working={isWorking ? "" : undefined}
          className="inline-flex flex-none items-center gap-1.5"
        >
          {isWorking && <WorkingDots />}
          <CardStatePill state={statusPill} />
        </span>
      </div>

      <div className="flex flex-col gap-0.5">
        <div className="text-body font-medium text-ink">{outcome.title || outcome.metric_name}</div>
        {outcome.goal && outcome.goal !== outcome.title && (
          <p className="m-0 text-meta leading-[1.45] text-ink-2">{outcome.goal}</p>
        )}
        {outcome.info && (
          <p title={outcome.info} className="m-0 truncate text-faint text-ink-3">
            {outcome.info}
          </p>
        )}
      </div>

      <div className="flex flex-col gap-2.5 rounded-[10px] border border-hair-2 bg-paper p-3">
        <div className="flex flex-wrap items-center justify-between gap-2 text-faint text-ink-3">
          <span>
            {outcome.metric_name} · {CADENCE_LABEL[outcome.cadence]}
          </span>
          {deltaLabel && (
            <span className="rounded-full bg-paper-3 px-2 py-0.5 font-medium text-ink-2 tabular-nums">
              {deltaLabel}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-baseline justify-between gap-3">
          <div className="flex flex-col">
            <span className="text-faint text-ink-3">Now</span>
            <span
              data-outcome-now=""
              className="text-[20px] leading-tight font-bold text-ink tabular-nums"
            >
              {currentValue !== null ? formatMetricValue(currentValue, outcome.unit) : "Measuring…"}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-meta">
            <div className="flex flex-col">
              <span className="text-faint text-ink-3">Baseline</span>
              <span className="font-medium text-ink tabular-nums">
                {formatMetricValue(outcome.baseline, outcome.unit)}
              </span>
            </div>
            <div className="flex flex-col">
              <span className="text-faint text-ink-3">Target</span>
              <span className="font-medium text-ink tabular-nums">
                {outcome.target !== null && outcome.target !== undefined
                  ? formatMetricValue(outcome.target, outcome.unit)
                  : "Pending"}
              </span>
            </div>
            {progress !== null && (
              <div className="flex flex-col">
                <span className="text-faint text-ink-3">Progress</span>
                <span data-outcome-progress="" className="font-medium text-ink tabular-nums">
                  {progress}%
                </span>
              </div>
            )}
          </div>
        </div>

        <OutcomeTrendChart
          metricName={outcome.metric_name}
          unit={outcome.unit}
          baseline={outcome.baseline ?? null}
          latest={outcome.latest_value ?? null}
          target={outcome.target ?? null}
          readings={outcome.readings}
        />
      </div>

      <div
        data-outcome-spend=""
        className="flex flex-col gap-2 rounded-[10px] border border-hair-2 bg-paper px-3 py-2.5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-baseline gap-1.5 text-meta text-ink-2">
            {spend.period === "none" ? (
              <>
                <span className="font-medium text-ink tabular-nums">
                  {formatUsd(spend.total_spent_usd)}
                </span>
                <span>spent</span>
                <span className="text-faint text-ink-3">· No cap</span>
              </>
            ) : (
              <>
                <span className="font-medium text-ink tabular-nums">
                  {formatUsd(spend.period_spent_usd)}
                </span>
                <span className="text-ink-3">/</span>
                <span className="font-medium text-ink tabular-nums">
                  {formatUsd(spend.limit_usd ?? 0)}
                </span>
                <span className="text-faint text-ink-3">· {BUDGET_PERIOD_LABEL[spend.period]}</span>
                {spend.period === "monthly" && spend.total_spent_usd > spend.period_spent_usd && (
                  <span className="text-faint text-ink-3 tabular-nums">
                    ({formatUsd(spend.total_spent_usd)} total)
                  </span>
                )}
              </>
            )}
          </div>
          {!editingBudget && (
            <Button type="button" size="sm" variant="quiet" onClick={openBudgetEditor}>
              {isPausedBudget ? "Raise budget" : "Adjust budget"}
            </Button>
          )}
        </div>

        {spendRatio !== null && (
          <div
            role="progressbar"
            aria-label="Budget spend"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(spendRatio)}
            className="h-1.5 w-full overflow-hidden rounded-full bg-paper-3"
          >
            <div
              className="h-full rounded-full bg-ink transition-[width] duration-200"
              style={{ width: `${spendRatio}%` }}
            />
          </div>
        )}

        {isPausedBudget && (
          <p className="m-0 text-meta font-medium text-ink">
            Budget reached. Raise the budget to resume.
          </p>
        )}

        {editingBudget && (
          <form
            noValidate
            className="flex flex-col gap-2 border-t border-hair-2 pt-2"
            onSubmit={(event) => {
              event.preventDefault();
              void saveBudget();
            }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-faint font-medium text-ink-3">Spend cap</span>
              <Segmented
                label="Budget period"
                size="sm"
                value={budgetPeriod}
                options={BUDGET_PERIOD_OPTIONS}
                disabled={updateBudget.isPending}
                onChange={handlePeriodChange}
              />
            </div>
            {budgetPeriod !== "none" && (
              <div className="flex flex-wrap items-center gap-1.5">
                {BUDGET_PRESETS.map((amount) => {
                  const active = Number(budgetInput) === amount;
                  return (
                    <button
                      key={amount}
                      type="button"
                      data-raw="chip"
                      disabled={updateBudget.isPending}
                      aria-pressed={active}
                      onClick={() => {
                        setBudgetError(null);
                        setBudgetInput(String(amount));
                      }}
                      className={cn(
                        "rounded-full border px-2.5 py-1 text-faint font-medium tabular-nums transition-colors",
                        active
                          ? "border-ink bg-paper-3 text-ink"
                          : "border-hair-2 bg-paper-2 text-ink-3 hover:border-hair hover:text-ink",
                      )}
                    >
                      ${amount}
                    </button>
                  );
                })}
                <input
                  type="number"
                  min="0.01"
                  step="any"
                  aria-label="Budget amount in USD"
                  aria-invalid={Boolean(budgetError) || undefined}
                  disabled={updateBudget.isPending}
                  value={budgetInput}
                  onChange={(event) => {
                    setBudgetError(null);
                    setBudgetInput(event.target.value);
                  }}
                  className={`${FIELD_LOOK} h-8 w-24 px-2.5 text-meta tabular-nums`}
                />
              </div>
            )}
            {budgetError && (
              <p role="alert" className="m-0 text-meta font-medium text-ink">
                {budgetError}
              </p>
            )}
            <div className="flex items-center justify-end gap-1.5">
              <Button
                type="button"
                size="sm"
                variant="quiet"
                disabled={updateBudget.isPending}
                onClick={() => {
                  setBudgetError(null);
                  setEditingBudget(false);
                }}
              >
                Cancel
              </Button>
              <Button type="submit" size="sm" variant="primary" disabled={updateBudget.isPending}>
                {updateBudget.isPending ? "Saving…" : "Save budget"}
              </Button>
            </div>
          </form>
        )}
      </div>

      {outcome.tasks.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <span className="text-faint font-medium text-ink-3">Plan · {outcome.tasks.length}</span>
          <ol aria-label="Outcome plan" className="m-0 flex list-none flex-col gap-1.5 p-0">
            {outcome.tasks.map((task, idx) => (
              <li
                key={`${task.title}-${idx}`}
                className="flex items-start justify-between gap-2 rounded-[10px] border border-hair-2 bg-paper px-2.5 py-2"
              >
                <div className="flex min-w-0 flex-1 items-start gap-2">
                  <span className="mt-0.5 flex-none text-faint font-medium text-ink-3 tabular-nums">
                    {idx + 1}.
                  </span>
                  <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                    <span className="text-meta font-medium text-ink">{task.title}</span>
                    {task.expected_effect && (
                      <span className="text-faint text-ink-3">{task.expected_effect}</span>
                    )}
                  </div>
                </div>
                <div className="flex flex-none items-center gap-1.5">
                  {task.estimated_usd !== null && task.estimated_usd !== undefined && (
                    <span className="text-faint text-ink-3 tabular-nums">
                      ~{formatUsd(task.estimated_usd)}
                    </span>
                  )}
                  <span className="rounded-full bg-paper-3 px-2 py-0.5 text-[11px] font-medium text-ink-2">
                    {TASK_STATUS_LABEL[task.status]}
                  </span>
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-end gap-1.5 border-t border-hair-2 pt-2.5">
        <Button
          type="button"
          size="sm"
          variant="deny"
          disabled={stopOutcome.isPending}
          onClick={() => setConfirmStop(true)}
        >
          Stop tracking
        </Button>
        <Button
          type="button"
          size="sm"
          variant="quiet"
          disabled={stopOutcome.isPending}
          onClick={() => void endOutcome("complete")}
        >
          Mark complete
        </Button>
      </div>

      {recent.length > 0 && <PastOutcomesList recent={recent} />}

      <AlertDialog open={confirmStop} onOpenChange={setConfirmStop}>
        <AlertDialogContent>
          <AlertDialogTitle className="m-0 font-display text-[16px] font-medium text-ink">
            Stop tracking {outcome.title || outcome.metric_name}?
          </AlertDialogTitle>
          <AlertDialogDescription className="m-0 text-meta text-ink-2">
            Stops work on this Outcome. Recorded progress and spend stay in Past Outcomes.
          </AlertDialogDescription>
          <div className="mt-2 flex items-center justify-end gap-2">
            <AlertDialogCancel asChild>
              <Button type="button" variant="quiet">
                Cancel
              </Button>
            </AlertDialogCancel>
            <Button
              type="button"
              variant="deny"
              disabled={stopOutcome.isPending}
              onClick={() => void endOutcome("stop")}
            >
              {stopOutcome.isPending ? "Stopping…" : "Stop tracking"}
            </Button>
          </div>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}

function PastOutcomesList({ recent }: { recent: readonly TeammateOutcomeView[] }) {
  const [open, setOpen] = useState(false);

  return (
    <div className="flex flex-col gap-2 border-t border-hair-2 pt-2.5">
      <button
        type="button"
        data-raw="row"
        aria-expanded={open}
        onClick={() => setOpen((was) => !was)}
        className="flex items-center justify-between gap-2 text-left text-faint font-medium text-ink-3 transition-colors hover:text-ink"
      >
        <span>Past Outcomes · {recent.length}</span>
        <Icon
          name="down"
          size="xs"
          className={cn("transition-transform motion-reduce:transition-none", open && "rotate-180")}
        />
      </button>
      {open && (
        <ul aria-label="Past Outcomes" className="m-0 flex list-none flex-col gap-1.5 p-0">
          {recent.map((item) => {
            const finalVal = item.latest_value ?? item.baseline ?? null;
            return (
              <li
                key={item.id}
                className="flex items-center justify-between gap-2 rounded-[10px] border border-hair-2 bg-paper px-2.5 py-2"
              >
                <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="truncate text-meta font-medium text-ink">
                    {item.title || item.metric_name}
                  </span>
                  <span className="truncate text-faint text-ink-3 tabular-nums">
                    {finalVal !== null
                      ? formatMetricValue(finalVal, item.unit)
                      : formatBudgetSummary(item.budget_period, item.budget_usd)}
                    {item.target !== null && item.target !== undefined
                      ? ` / ${formatMetricValue(item.target, item.unit)}`
                      : ""}
                    {item.spend.total_spent_usd > 0
                      ? ` · ${formatUsd(item.spend.total_spent_usd)}`
                      : ""}
                  </span>
                </div>
                <CardStatePill state={OUTCOME_STATUS_PILL[item.status]} />
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
