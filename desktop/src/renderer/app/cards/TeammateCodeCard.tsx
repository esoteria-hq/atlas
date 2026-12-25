// Compact delegated Atlas Code cards inside a Teammate's chat: one card for a single coding
// session, or one grouped card of compact rows when a Teammate launched several in the same turn.
import { useQueryClient } from "@tanstack/react-query";
import type {
  CodeApprovalMode,
  TeammateCodeSessionCard,
  TeammateCodeSessionState,
} from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { invalidateTeammates } from "../../api/teammates";
import {
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardProblem,
  type CardState,
  CardStatePill,
} from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { WorkingDots } from "../../components/working-dots";
import type { TranscriptMessage } from "../../store/chat";
import { useNavigator } from "../../store/nav";
import { useCardRequest } from "./use-card-request";

export const TEAMMATE_CODE_PILL: Record<TeammateCodeSessionState, CardState> = {
  working: { word: "Working", tone: "working" },
  needs_you: { word: "Needs you", tone: "handed" },
  done: { word: "Done", tone: "success" },
  failed: { word: "Failed", tone: "failure" },
  stopped: { word: "Stopped", tone: "quiet" },
  idle: { word: "Idle", tone: "quiet" },
};

const APPROVAL_MODE_LABEL: Record<CodeApprovalMode, string> = {
  auto: "Auto",
  ask: "Ask",
  plan: "Plan",
};

const CLOCK_SKEW_MS = 2_000;
const EMPTY_MAP = new Map<string, TeammateCodeSessionCard[]>();
const EMPTY_LIST: TeammateCodeSessionCard[] = [];

interface PlacedTeammateCodeCards {
  byReplyId: Map<string, TeammateCodeSessionCard[]>;
  trailing: TeammateCodeSessionCard[];
}

interface TurnWindow {
  replyId: string;
  startMs: number;
  endMs: number;
}

/** Places each delegated Atlas Code session under the Teammate turn's assistant reply (or at the
 * end of the transcript when launched before that reply landed). */
export function placeTeammateCodeCards(
  messages: readonly TranscriptMessage[],
  sessions: readonly TeammateCodeSessionCard[],
  options?: { hasOlder?: boolean },
): PlacedTeammateCodeCards {
  if (sessions.length === 0) return { byReplyId: EMPTY_MAP, trailing: EMPTY_LIST };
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

  const ordered = [...sessions].sort((a, b) => a.created_at - b.created_at);
  const byReplyId = new Map<string, TeammateCodeSessionCard[]>();
  const trailing: TeammateCodeSessionCard[] = [];

  const pushToReply = (replyId: string, card: TeammateCodeSessionCard) => {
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
    if (!hasOlder && messages.length > 0 && turns.length === 0 && trailingRepStartMs === null) {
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

export function useStopTeammateCodeSession(card: TeammateCodeSessionCard) {
  const engine = useEngine();
  const queries = useQueryClient();
  const { busy, problem, request } = useCardRequest();
  const press = () => {
    const taskId = card.task_id;
    if (!taskId) return Promise.resolve(false);
    return request(async () => {
      await engine.once("task.stop", { task_id: taskId });
      invalidateTeammates(queries, card.teammate_id);
    }, "Atlas couldn't stop that coding session.");
  };
  return { busy, problem, press };
}

export function TeammateCodeCards({ cards }: { cards: readonly TeammateCodeSessionCard[] }) {
  const [only, ...more] = cards;
  if (!only) return null;
  return more.length === 0 ? (
    <TeammateCodeSingleCard card={only} />
  ) : (
    <TeammateCodeGroupCard cards={cards} />
  );
}

function TeammateCodeSingleCard({ card }: { card: TeammateCodeSessionCard }) {
  const navigator = useNavigator();
  const stop = useStopTeammateCodeSession(card);
  const working = card.state === "working";
  const needsYou = card.state === "needs_you";
  const canStop = working && Boolean(card.task_id);
  const approvalLabel =
    working && card.approval_mode ? APPROVAL_MODE_LABEL[card.approval_mode] : null;
  const note = card.note?.trim() ?? "";
  const openSession = () => navigator.go("session", { id: card.code_session_id });

  return (
    <div data-teammate-code-card="" data-state={card.state}>
      <CardFrame label={card.title} compact>
        <CardHead
          icon="eng"
          kind="Atlas Code"
          tag={
            <span
              role="status"
              data-working={working ? "" : undefined}
              className="flex items-center gap-1.5"
            >
              {working && <WorkingDots />}
              <CardStatePill state={TEAMMATE_CODE_PILL[card.state]} />
            </span>
          }
        />
        <div className="flex flex-col gap-1">
          <CardHeading>{card.title}</CardHeading>
          <CodeSessionMeta
            repo={card.repo}
            branch={card.branch}
            deviceName={card.device_name}
            approvalLabel={approvalLabel}
          />
        </div>
        {note && (
          <p
            title={note}
            className="m-0 truncate rounded-inset bg-paper px-2.5 py-1.5 text-meta text-ink-2 select-text"
          >
            {note}
          </p>
        )}
        {stop.problem && <CardProblem>{stop.problem}</CardProblem>}
        <CardFoot>
          {canStop && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={stop.busy}
              onClick={() => void stop.press()}
            >
              {stop.busy ? "Stopping…" : "Stop"}
            </Button>
          )}
          <Button
            type="button"
            variant={needsYou ? "primary" : "quiet"}
            size="sm"
            onClick={openSession}
          >
            {needsYou ? "Review in Code" : "Open"}
          </Button>
        </CardFoot>
      </CardFrame>
    </div>
  );
}

function TeammateCodeGroupCard({ cards }: { cards: readonly TeammateCodeSessionCard[] }) {
  const label = `Atlas Code · ${cards.length} sessions` as const;
  const summary = groupSummaryPill(cards);
  const working = summary.tone === "working";

  return (
    <div data-teammate-code-card="group">
      <CardFrame label={label} compact>
        <CardHead
          icon="eng"
          kind={label}
          tag={
            <span
              role="status"
              data-working={working ? "" : undefined}
              className="flex items-center gap-1.5"
            >
              {working && <WorkingDots />}
              <CardStatePill state={summary} />
            </span>
          }
        />
        <ul className="m-0 flex list-none flex-col divide-y divide-hair-2 p-0">
          {cards.map((card) => (
            <TeammateCodeGroupRow key={card.code_session_id} card={card} />
          ))}
        </ul>
      </CardFrame>
    </div>
  );
}

function TeammateCodeGroupRow({ card }: { card: TeammateCodeSessionCard }) {
  const navigator = useNavigator();
  const stop = useStopTeammateCodeSession(card);
  const working = card.state === "working";
  const needsYou = card.state === "needs_you";
  const canStop = working && Boolean(card.task_id);
  const note = card.note?.trim() ?? "";
  const openSession = () => navigator.go("session", { id: card.code_session_id });

  return (
    <li
      data-teammate-code-row={card.code_session_id}
      aria-busy={stop.busy || undefined}
      className="flex min-w-0 items-center gap-2.5 py-2 first:pt-0 last:pb-0"
    >
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="truncate text-body font-medium text-ink">{card.title}</span>
        <CodeSessionMeta repo={card.repo} branch={card.branch} deviceName={card.device_name} />
        {note && (
          <span title={note} className="truncate text-faint text-ink-2">
            {note}
          </span>
        )}
        {stop.problem && <CardProblem>{stop.problem}</CardProblem>}
      </div>
      <span
        role="status"
        data-working={working ? "" : undefined}
        className="flex flex-none items-center gap-1.5"
      >
        <CardStatePill state={TEAMMATE_CODE_PILL[card.state]} />
      </span>
      <div className="flex flex-none items-center gap-1">
        {canStop && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={stop.busy}
            onClick={() => void stop.press()}
          >
            {stop.busy ? "Stopping…" : "Stop"}
          </Button>
        )}
        <Button
          type="button"
          variant={needsYou ? "primary" : "quiet"}
          size="sm"
          onClick={openSession}
        >
          {needsYou ? "Review" : "Open"}
        </Button>
      </div>
    </li>
  );
}

function groupSummaryPill(cards: readonly TeammateCodeSessionCard[]): CardState {
  const needsYouCount = cards.filter((card) => card.state === "needs_you").length;
  if (needsYouCount > 0) return { tone: "handed", word: "Needs you" };
  const workingCount = cards.filter((card) => card.state === "working").length;
  if (workingCount > 0) return { tone: "working", word: `${workingCount} working` };
  const failedCount = cards.filter((card) => card.state === "failed").length;
  if (failedCount > 0) {
    return {
      tone: "failure",
      word: failedCount === cards.length ? "Failed" : `${failedCount} failed`,
    };
  }
  const doneCount = cards.filter((card) => card.state === "done").length;
  if (doneCount === cards.length) return { tone: "success", word: "Done" };
  const stoppedCount = cards.filter((card) => card.state === "stopped").length;
  if (stoppedCount > 0) return { tone: "quiet", word: "Stopped" };
  return { tone: "quiet", word: "Idle" };
}

export function CodeSessionMeta({
  repo,
  branch,
  deviceName,
  approvalLabel,
}: {
  repo: string;
  branch: string;
  deviceName?: string | undefined;
  approvalLabel?: string | null | undefined;
}) {
  const hasRepo = Boolean(repo);
  const hasBranch = Boolean(branch);
  const hasDevice = Boolean(deviceName);
  const hasMode = Boolean(approvalLabel);
  if (!hasRepo && !hasBranch && !hasDevice && !hasMode) return null;

  return (
    <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-meta text-ink-3">
      {hasRepo && <span className="min-w-0 truncate text-ink-2">{repo}</span>}
      {hasRepo && hasBranch && <Sep />}
      {hasBranch && (
        <span className="max-w-[14rem] truncate font-mono text-faint text-ink-2">{branch}</span>
      )}
      {hasDevice && (
        <>
          {(hasRepo || hasBranch) && <Sep />}
          <span className="min-w-0 truncate">{deviceName}</span>
        </>
      )}
      {hasMode && (
        <>
          {(hasRepo || hasBranch || hasDevice) && <Sep />}
          <span>{approvalLabel}</span>
        </>
      )}
    </div>
  );
}

function Sep() {
  return (
    <span aria-hidden="true" className="text-ink-3/60">
      ·
    </span>
  );
}
