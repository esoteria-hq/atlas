// In-chat versioned Teammate Outcome cards: metric confirmation, plan/change/budget approval,
// and completion/stop confirmation rendered inline under the turn that proposed them.
import { useState } from "react";
import type {
  OutcomeBudgetPeriod,
  OutcomeCardKind,
  OutcomeCardState,
  OutcomePlanDecision,
  TeammateOutcomeCardView,
  TeammateOutcomeView,
} from "../../../contract/generated";
import { useAnswerOutcomeMetric, useDecideOutcomePlan } from "../../api/teammates";
import {
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardProblem,
  type CardState,
  CardStatePill,
  CardSub,
} from "../../components/card-frame";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { FIELD_LOOK } from "../../components/ui/field";
import { Segmented } from "../../components/ui/segmented";
import { cn } from "../../lib/utils";
import type { TranscriptMessage } from "../../store/chat";
import {
  BUDGET_PERIOD_OPTIONS,
  BUDGET_PRESETS,
  CADENCE_LABEL,
  formatBudgetSummary,
  formatMetricValue,
  formatUsd,
  INVALID_BUDGET_ERROR,
  parsePositiveBudgetUsd,
} from "../teammates/outcome-format";
import { useCardRequest } from "./use-card-request";

const CLOCK_SKEW_MS = 2_000;
const EMPTY_MAP = new Map<string, TeammateOutcomeCardView[]>();
const EMPTY_LIST: TeammateOutcomeCardView[] = [];

interface PlacedTeammateOutcomeCards {
  byReplyId: Map<string, TeammateOutcomeCardView[]>;
  trailing: TeammateOutcomeCardView[];
}

interface TurnWindow {
  replyId: string;
  startMs: number;
  endMs: number;
}

/** Places each Teammate Outcome card under the assistant turn that proposed it (or trailing when
 * proposed after the last reply or in an otherwise empty transcript). */
export function placeTeammateOutcomeCards(
  messages: readonly TranscriptMessage[],
  cards: readonly TeammateOutcomeCardView[],
  options?: { hasOlder?: boolean },
): PlacedTeammateOutcomeCards {
  if (cards.length === 0) return { byReplyId: EMPTY_MAP, trailing: EMPTY_LIST };
  const hasOlder = options?.hasOlder ?? false;
  const turns: TurnWindow[] = [];
  let lastAtlasIndex = -1;

  for (let i = 0; i < messages.length; i += 1) {
    const message = messages[i];
    if (!message || message.role !== "atlas" || message.handoff) continue;
    lastAtlasIndex = i;
    const prev = i > 0 ? messages[i - 1] : undefined;
    const prevStart = prev?.role === "rep" ? prev.sentAt : null;
    const replyAt = message.sentAt;
    const startMs =
      prevStart !== null && replyAt !== null
        ? Math.min(prevStart, replyAt)
        : (prevStart ?? replyAt ?? 0);
    let endMs = Infinity;
    for (let j = i + 1; j < messages.length; j += 1) {
      const next = messages[j];
      if (!next || next.handoff) continue;
      if (next.sentAt !== null) {
        endMs = next.sentAt;
        break;
      }
    }
    turns.push({ replyId: message.id, startMs, endMs });
  }

  let trailingRepStartMs: number | null = null;
  for (let i = lastAtlasIndex + 1; i < messages.length; i += 1) {
    const message = messages[i];
    if (message?.role === "rep" && !message.handoff) {
      trailingRepStartMs = message.sentAt;
      break;
    }
  }

  const ordered = [...cards].sort((a, b) => a.created_at - b.created_at);
  const byReplyId = new Map<string, TeammateOutcomeCardView[]>();
  const trailing: TeammateOutcomeCardView[] = [];

  const pushToReply = (replyId: string, card: TeammateOutcomeCardView) => {
    const list = byReplyId.get(replyId);
    if (list) list.push(card);
    else byReplyId.set(replyId, [card]);
  };

  for (const card of ordered) {
    const createdMs = card.created_at * 1000;
    if (trailingRepStartMs !== null && createdMs >= trailingRepStartMs) {
      trailing.push(card);
      continue;
    }
    const exactTurn = findMatchingTurn(turns, createdMs, 0);
    if (exactTurn) {
      pushToReply(exactTurn.replyId, card);
      continue;
    }
    if (trailingRepStartMs !== null && createdMs >= trailingRepStartMs - CLOCK_SKEW_MS) {
      trailing.push(card);
      continue;
    }
    const skewedTurn = findMatchingTurn(turns, createdMs, CLOCK_SKEW_MS);
    if (skewedTurn) {
      pushToReply(skewedTurn.replyId, card);
      continue;
    }
    if (!hasOlder && turns.length === 0) {
      trailing.push(card);
    }
  }

  return { byReplyId, trailing };
}

function findMatchingTurn(
  turns: readonly TurnWindow[],
  createdMs: number,
  skewMs: number,
): TurnWindow | null {
  for (let i = turns.length - 1; i >= 0; i -= 1) {
    const turn = turns[i];
    if (!turn) continue;
    if (createdMs >= turn.startMs - skewMs && createdMs < turn.endMs) return turn;
  }
  return null;
}

function cardPillState(kind: OutcomeCardKind, state: OutcomeCardState): CardState {
  if (state === "pending") return { word: "Pending", tone: "handed" };
  if (state === "superseded") return { word: "Superseded", tone: "quiet" };
  if (kind === "metric") {
    return state === "approved"
      ? { word: "Tracking", tone: "success" }
      : { word: "Dismissed", tone: "quiet" };
  }
  return state === "approved"
    ? { word: "Approved", tone: "success" }
    : { word: "Not approved", tone: "quiet" };
}

function cardKindMeta(kind: OutcomeCardKind): string | undefined {
  switch (kind) {
    case "metric":
      return "Metric";
    case "plan":
      return "Plan";
    case "change":
      return "Change";
    case "budget":
      return "Budget";
    case "complete":
      return "Completion";
    case "stop":
      return "Stop";
  }
}

export function TeammateOutcomeCards({
  cards,
  activeOutcome = null,
}: {
  cards: readonly TeammateOutcomeCardView[];
  activeOutcome?: TeammateOutcomeView | null;
}) {
  if (cards.length === 0) return null;
  return (
    <div className="flex flex-col gap-2">
      {cards.map((card) => (
        <TeammateOutcomeCard
          key={card.id}
          card={card}
          latestValue={
            activeOutcome && activeOutcome.id === card.outcome_id
              ? (activeOutcome.latest_value ?? null)
              : null
          }
        />
      ))}
    </div>
  );
}

function TeammateOutcomeCard({
  card,
  latestValue,
}: {
  card: TeammateOutcomeCardView;
  latestValue: number | null;
}) {
  if (card.kind === "metric") return <MetricOutcomeCard card={card} />;
  if (card.kind === "complete" || card.kind === "stop") {
    return <TerminalOutcomeCard card={card} latestValue={latestValue} />;
  }
  return <PlanOutcomeCard card={card} />;
}

function MetricOutcomeCard({ card }: { card: TeammateOutcomeCardView }) {
  const answerMetric = useAnswerOutcomeMetric();
  const { busy, problem, request } = useCardRequest();
  const heading = card.metric_name || card.title || "Outcome metric";
  const pill = cardPillState("metric", card.state);

  const respond = (answer: "track" | "dismiss") =>
    void request(async () => {
      await answerMetric.mutateAsync({ outcome_id: card.outcome_id, answer });
    }, "Atlas couldn't save your answer.");

  return (
    <div
      data-teammate-outcome-card=""
      data-card-id={card.id}
      data-kind={card.kind}
      data-state={card.state}
    >
      <CardFrame label={heading} compact>
        <CardHead
          icon="target"
          kind="Outcome"
          meta={cardKindMeta("metric")}
          tag={
            <span role="status" className="flex items-center">
              <CardStatePill state={pill} />
            </span>
          }
        />
        <div className="flex flex-col gap-1">
          <CardHeading>{heading}</CardHeading>
          {card.goal && card.goal !== heading && <CardSub>{card.goal}</CardSub>}
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-inset bg-paper px-2.5 py-2 text-meta text-ink-2">
          <span>
            <span className="text-ink-3">Baseline </span>
            <span className="font-medium text-ink tabular-nums">
              {card.baseline !== null && card.baseline !== undefined
                ? formatMetricValue(card.baseline, card.unit)
                : "Measuring baseline…"}
            </span>
          </span>
          <span>
            <span className="text-ink-3">Cadence </span>
            <span className="font-medium text-ink">{CADENCE_LABEL[card.cadence]}</span>
          </span>
          <span className="text-faint text-ink-3">
            {card.direction === "down" ? "Lower is better" : "Higher is better"}
          </span>
        </div>
        {card.note && <p className="m-0 text-meta text-ink-2">{card.note}</p>}
        {problem && <CardProblem>{problem}</CardProblem>}
        {card.state === "pending" && (
          <CardFoot>
            <Button
              type="button"
              variant="quiet"
              size="sm"
              disabled={busy}
              onClick={() => respond("dismiss")}
            >
              Dismiss
            </Button>
            <Button
              type="button"
              variant="primary"
              size="sm"
              disabled={busy}
              onClick={() => respond("track")}
            >
              {busy ? "Saving…" : "Track goal"}
            </Button>
          </CardFoot>
        )}
      </CardFrame>
    </div>
  );
}

function PlanOutcomeCard({ card }: { card: TeammateOutcomeCardView }) {
  const decidePlan = useDecideOutcomePlan();
  const { busy, problem, request } = useCardRequest();
  const [supersededLocally, setSupersededLocally] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [budgetPeriod, setBudgetPeriod] = useState<OutcomeBudgetPeriod>(card.budget_period);
  const [budgetInput, setBudgetInput] = useState<string>(
    card.budget_usd !== null && card.budget_usd !== undefined ? String(card.budget_usd) : "15",
  );

  const effectiveState: OutcomeCardState = supersededLocally ? "superseded" : card.state;
  const heading = card.title || card.metric_name || "Outcome plan";
  const pill = cardPillState(card.kind, effectiveState);
  const diffPrevious = card.kind !== "plan" ? (card.previous ?? null) : null;
  const titleChanged = Boolean(
    diffPrevious && diffPrevious.title && diffPrevious.title !== card.title,
  );
  const goalChanged = Boolean(diffPrevious && diffPrevious.goal && diffPrevious.goal !== card.goal);
  const targetChanged = Boolean(
    diffPrevious &&
    diffPrevious.target !== null &&
    diffPrevious.target !== undefined &&
    diffPrevious.target !== card.target,
  );
  const budgetChanged = Boolean(
    diffPrevious &&
    (diffPrevious.budget_period !== card.budget_period ||
      diffPrevious.budget_usd !== card.budget_usd),
  );
  const tasks = card.tasks ?? [];
  const primaryLabel =
    card.kind === "plan"
      ? "Start Outcome"
      : card.kind === "change"
        ? "Approve change"
        : "Approve budget";

  const handlePeriodChange = (next: OutcomeBudgetPeriod) => {
    setValidationError(null);
    setBudgetPeriod(next);
    if (next !== "none" && parsePositiveBudgetUsd(budgetInput) === null) {
      setBudgetInput("15");
    }
  };

  const decide = (decision: OutcomePlanDecision) => {
    setValidationError(null);
    let parsedUsd: number | null = null;
    if (decision === "approve" && budgetPeriod !== "none") {
      parsedUsd = parsePositiveBudgetUsd(budgetInput);
      if (parsedUsd === null) {
        setValidationError(INVALID_BUDGET_ERROR);
        return;
      }
    }
    void request(async () => {
      const res = await decidePlan.mutateAsync({
        outcome_id: card.outcome_id,
        revision: card.revision,
        decision,
        ...(decision === "approve"
          ? {
              budget_period: budgetPeriod,
              budget_usd: budgetPeriod === "none" ? null : parsedUsd,
            }
          : {}),
      });
      if (res.result === "superseded") {
        setSupersededLocally(true);
        toast("Replaced by a newer proposal");
      }
    }, "Atlas couldn't save your decision.");
  };

  return (
    <div
      data-teammate-outcome-card=""
      data-card-id={card.id}
      data-kind={card.kind}
      data-state={effectiveState}
    >
      <CardFrame label={heading} compact>
        <CardHead
          icon="target"
          kind="Outcome"
          meta={cardKindMeta(card.kind)}
          tag={
            <span role="status" className="flex items-center">
              <CardStatePill state={pill} />
            </span>
          }
        />

        <div className="flex flex-col gap-1">
          <CardHeading>
            {titleChanged && diffPrevious && (
              <span className="mr-1.5 font-normal text-ink-3 line-through">
                {diffPrevious.title}
              </span>
            )}
            <span>{heading}</span>
          </CardHeading>
          {card.goal && (
            <CardSub>
              {goalChanged && diffPrevious && (
                <span className="mr-1.5 text-ink-3 line-through">{diffPrevious.goal}</span>
              )}
              <span>{card.goal}</span>
            </CardSub>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-inset bg-paper px-2.5 py-2 text-meta text-ink-2">
          <span>
            <span className="text-ink-3">{card.metric_name || "Metric"} </span>
            <span className="font-medium text-ink tabular-nums">
              {card.baseline !== null && card.baseline !== undefined
                ? formatMetricValue(card.baseline, card.unit)
                : "Pending"}
            </span>
            <span aria-hidden="true" className="mx-1 text-ink-3">
              →
            </span>
            {targetChanged && diffPrevious && (
              <span className="mr-1.5 text-ink-3 line-through tabular-nums">
                {formatMetricValue(diffPrevious.target, card.unit)}
              </span>
            )}
            <span className="font-medium text-ink tabular-nums">
              {formatMetricValue(card.target, card.unit)}
            </span>
          </span>
          <span>
            <span className="text-ink-3">Cadence </span>
            <span className="font-medium text-ink">{CADENCE_LABEL[card.cadence]}</span>
          </span>
          {(effectiveState !== "pending" || budgetChanged) && (
            <span>
              <span className="text-ink-3">Budget </span>
              {budgetChanged && diffPrevious && (
                <span className="mr-1.5 text-ink-3 line-through">
                  {formatBudgetSummary(diffPrevious.budget_period, diffPrevious.budget_usd)}
                </span>
              )}
              <span className="font-medium text-ink">
                {formatBudgetSummary(card.budget_period, card.budget_usd)}
              </span>
            </span>
          )}
        </div>

        {tasks.length > 0 && (
          <div className="flex flex-col gap-1">
            <span className="text-faint font-medium text-ink-3">
              Planned steps · {tasks.length}
            </span>
            <ol className="m-0 flex list-none flex-col gap-1.5 p-0">
              {tasks.map((task, idx) => (
                <li
                  key={`${task.title}-${idx}`}
                  className="flex items-start justify-between gap-2 rounded-inset bg-paper px-2.5 py-1.5"
                >
                  <div className="flex min-w-0 flex-1 items-start gap-2">
                    <span className="mt-px flex-none text-faint font-medium text-ink-3 tabular-nums">
                      {idx + 1}.
                    </span>
                    <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                      <span className="text-meta font-medium text-ink">{task.title}</span>
                      {task.expected_effect && (
                        <span className="text-faint text-ink-3">{task.expected_effect}</span>
                      )}
                    </div>
                  </div>
                  {task.estimated_usd !== null && task.estimated_usd !== undefined && (
                    <span className="flex-none text-faint text-ink-3 tabular-nums">
                      ~{formatUsd(task.estimated_usd)}
                    </span>
                  )}
                </li>
              ))}
            </ol>
          </div>
        )}

        {card.note && <p className="m-0 text-meta text-ink-2">{card.note}</p>}

        {effectiveState === "superseded" && (
          <p className="m-0 text-meta text-ink-3">Replaced by a newer proposal</p>
        )}

        {effectiveState === "pending" && (
          <div className="flex flex-col gap-2 rounded-inset border border-hair-2 bg-paper px-2.5 py-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-faint font-medium text-ink-3">Spend cap</span>
              <Segmented
                label="Budget period"
                size="sm"
                value={budgetPeriod}
                options={BUDGET_PERIOD_OPTIONS}
                disabled={busy}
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
                      disabled={busy}
                      aria-pressed={active}
                      onClick={() => {
                        setValidationError(null);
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
                  aria-invalid={Boolean(validationError) || undefined}
                  disabled={busy}
                  value={budgetInput}
                  onChange={(event) => {
                    setValidationError(null);
                    setBudgetInput(event.target.value);
                  }}
                  className={`${FIELD_LOOK} h-8 w-24 px-2.5 text-meta tabular-nums`}
                />
              </div>
            )}
          </div>
        )}

        {(validationError || problem) && <CardProblem>{validationError ?? problem}</CardProblem>}

        {effectiveState === "pending" && (
          <CardFoot>
            <Button
              type="button"
              variant="quiet"
              size="sm"
              disabled={busy}
              onClick={() => decide("decline")}
            >
              Not now
            </Button>
            <Button
              type="button"
              variant="primary"
              size="sm"
              disabled={busy}
              onClick={() => decide("approve")}
            >
              {busy ? "Saving…" : primaryLabel}
            </Button>
          </CardFoot>
        )}
      </CardFrame>
    </div>
  );
}

function TerminalOutcomeCard({
  card,
  latestValue,
}: {
  card: TeammateOutcomeCardView;
  latestValue: number | null;
}) {
  const decidePlan = useDecideOutcomePlan();
  const { busy, problem, request } = useCardRequest();
  const [supersededLocally, setSupersededLocally] = useState(false);

  const effectiveState: OutcomeCardState = supersededLocally ? "superseded" : card.state;
  const isStop = card.kind === "stop";
  const name = card.title || card.metric_name || "Outcome";
  const heading = isStop ? `Stop tracking: ${name}` : `Mark as complete: ${name}`;
  const pill = cardPillState(card.kind, effectiveState);
  const nowValue = latestValue ?? card.baseline ?? null;

  const decide = (decision: OutcomePlanDecision) =>
    void request(async () => {
      const res = await decidePlan.mutateAsync({
        outcome_id: card.outcome_id,
        revision: card.revision,
        decision,
      });
      if (res.result === "superseded") {
        setSupersededLocally(true);
        toast("Replaced by a newer proposal");
      }
    }, "Atlas couldn't save your decision.");

  return (
    <div
      data-teammate-outcome-card=""
      data-card-id={card.id}
      data-kind={card.kind}
      data-state={effectiveState}
    >
      <CardFrame label={heading} compact>
        <CardHead
          icon="target"
          kind="Outcome"
          meta={cardKindMeta(card.kind)}
          tag={
            <span role="status" className="flex items-center">
              <CardStatePill state={pill} />
            </span>
          }
        />
        <CardHeading>{heading}</CardHeading>
        {isStop ? (
          <p className="m-0 text-meta text-ink-2">Stops work on this Outcome.</p>
        ) : (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-inset bg-paper px-2.5 py-2 text-meta text-ink-2">
            <span>
              <span className="text-ink-3">Baseline </span>
              <span className="font-medium text-ink tabular-nums">
                {formatMetricValue(card.baseline, card.unit)}
              </span>
            </span>
            <span>
              <span className="text-ink-3">Now </span>
              <span className="font-medium text-ink tabular-nums">
                {formatMetricValue(nowValue, card.unit)}
              </span>
            </span>
            <span>
              <span className="text-ink-3">Target </span>
              <span className="font-medium text-ink tabular-nums">
                {formatMetricValue(card.target, card.unit)}
              </span>
            </span>
          </div>
        )}
        {card.note && <p className="m-0 text-meta text-ink-2">{card.note}</p>}
        {effectiveState === "superseded" && (
          <p className="m-0 text-meta text-ink-3">Replaced by a newer proposal</p>
        )}
        {problem && <CardProblem>{problem}</CardProblem>}
        {effectiveState === "pending" && (
          <CardFoot>
            <Button
              type="button"
              variant="quiet"
              size="sm"
              disabled={busy}
              onClick={() => decide("decline")}
            >
              Not now
            </Button>
            <Button
              type="button"
              variant={isStop ? "deny" : "primary"}
              size="sm"
              disabled={busy}
              onClick={() => decide("approve")}
            >
              {busy ? "Saving…" : isStop ? "Stop tracking" : "Mark as complete"}
            </Button>
          </CardFoot>
        )}
      </CardFrame>
    </div>
  );
}
