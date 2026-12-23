// Calm inline notice card when Atlas's reply is interrupted or waiting on model/plan availability.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { SubscriptionName } from "../../../contract/generated";
import { AlreadyDone, reason } from "../../../shared/engine-client";
import { useEngine } from "../../api/engine-context";
import { useCodeHarnesses, useCodeSession, useCodeSessionUpdate } from "../../api/code-sessions";
import { MODEL_KEY, modelKeyQuery } from "../../api/model-key";
import {
  isUsedUp,
  PLAN_NAME,
  PLAN_OF_PROGRAM,
  planNamed,
  usePlanUsage,
} from "../../api/plan-usage";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { ERRORS } from "../../store/chat-transcript";
import { useNavigator } from "../../store/nav";
import type { AskAgain } from "./AnswerKeys";
import { useChatStores } from "./chat-context";
import { useSessionId } from "./FileCards";

const LEGACY_PREFIX = /^Atlas couldn't finish this reply\.\s*/i;
const LANGUAGE_SETTINGS = /Settings\s*[›>]\s*Language/i;
const PLAN_LIMIT_HINT = /(usage limit|rate.?limit|quota)/i;
const TRAILING_ACTION_HINT =
  /\s*Send it again,\s*or switch back to a key in Settings\s*[›>]\s*Language\.?\s*$/i;
const TECHNICAL_CAUSE =
  /(codex|claude|openai|anthropic|started a tool|tool of its own|http\b|status\s+\d|rate.?limit|timeout|timed out|socket|provider|api key|quota)/i;
const PROVIDER_CAUSE = /(codex|claude|openai|anthropic|provider|model)/i;

interface DescribedError {
  held: boolean;
  title: string;
  summary: string;
  detail: string | null;
  languageSettings: boolean;
  planLimit: boolean;
}

function describeReplyError(raw: string): DescribedError {
  if (raw === ERRORS.heldOnModel || raw === ERRORS.heldOnAllowance) {
    return {
      held: true,
      title: "Waiting to answer",
      summary: raw,
      detail: null,
      languageSettings: false,
      planLimit: false,
    };
  }
  const trimmed = raw.replace(LEGACY_PREFIX, "").trim();
  const languageSettings = LANGUAGE_SETTINGS.test(trimmed);
  const planLimit = PLAN_LIMIT_HINT.test(trimmed);
  const cause = trimmed.replace(TRAILING_ACTION_HINT, "").trim() || trimmed;
  const technical = cause.length > 120 || TECHNICAL_CAUSE.test(cause);
  if (technical) {
    return {
      held: false,
      title: planLimit ? "Subscription usage limit reached" : "Reply interrupted",
      summary: planLimit
        ? cause
        : languageSettings || PROVIDER_CAUSE.test(cause)
          ? "Something went wrong with the selected AI provider before Atlas finished."
          : "Something went wrong before Atlas finished.",
      detail: planLimit ? null : cause,
      languageSettings,
      planLimit,
    };
  }
  return {
    held: false,
    title: planLimit ? "Subscription usage limit reached" : "Reply interrupted",
    summary: cause || "Something went wrong before Atlas finished.",
    detail: null,
    languageSettings,
    planLimit,
  };
}

/** The coding programs a chat may be handed to, the best known first; Atlas's runs on any model. */
const HANDED_TO = ["claude_code", "codex", "antigravity", "atlas"];
const MOST_OFFERED = 2;

/** Said for the user when they press to carry on. Never their question asked again: that takes back
 * what the stopped turn had already done, which the next program is to be told of. */
const CARRY_ON = "Carry on from where this stopped.";

interface CarryOn {
  readonly label: string;
  readonly run: () => Promise<void>;
}

/** At a coding program's limit, the others on this computer that can go on with the same work, each
 * one press: the chat switches to it, and it is told all that was done. */
function useOtherPrograms(limited: boolean, askAgain: AskAgain | null): readonly CarryOn[] {
  const { chat } = useChatStores();
  const sessionId = useSessionId();
  const bound = useCodeSession(limited ? sessionId : null).data;
  const update = useCodeSessionUpdate();
  const harness = bound?.harness ?? "atlas";
  const offered = limited && askAgain !== null && Boolean(bound) && harness !== "atlas";
  const installed = useCodeHarnesses(sessionId, offered).data ?? [];
  const plans = usePlanUsage(["claude", "chatgpt"], offered)?.plans ?? [];
  if (!offered || !sessionId) return [];
  const chats = plans.filter((plan) => plan.role !== "program");
  const hasRoom = (id: string) =>
    id === "atlas"
      ? chats.length === 0 || chats.some((plan) => !isUsedUp(plan))
      : !isUsedUp(planNamed(plans, PLAN_OF_PROGRAM[id]));
  return HANDED_TO.filter((id) => id !== harness && hasRoom(id))
    .flatMap((id) => installed.filter((each) => each.id === id && each.installed !== false))
    .slice(0, MOST_OFFERED)
    .map((each) => ({
      label: `Carry on with ${each.name}`,
      run: async () => {
        const moved = await attempt(
          update.mutateAsync({ session_id: sessionId, harness: each.id }),
        );
        if (!moved.ok) toast(`Atlas couldn't switch: ${reason(moved.error)}`);
        else if (!chat.send(CARRY_ON)) toast("Atlas can't take that yet. Press it again.");
      },
    }));
}

/** The plan a user with one plan could add, so the next limit doesn't stop them. */
function otherPlan(shown: { subscription: { name: SubscriptionName } | null } | undefined) {
  const only = shown?.subscription?.name;
  return only ? (only === "claude" ? "chatgpt" : "claude") : null;
}

export function ReplyErrorCard({ error, askAgain }: { error: string; askAgain: AskAgain | null }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const [approving, setApproving] = useState(false);
  const described = describeReplyError(error);
  const modelKey = useQuery({ ...modelKeyQuery(engine), enabled: described.planLimit });
  const shown = modelKey.data;
  const others = useOtherPrograms(described.planLimit, askAgain);
  const sessionId = useSessionId();
  const inCode = useCodeSession(described.planLimit ? sessionId : null).data != null;
  const missing = inCode || shown?.waterfall?.backup ? null : otherPlan(shown);
  const savedProvider =
    described.planLimit &&
    !inCode &&
    shown?.subscription &&
    shown.provider &&
    !shown.refused &&
    !shown.waterfall?.paid_fallback
      ? (shown.providers.find((p) => p.name === shown.provider)?.shown ?? shown.provider)
      : null;

  const approvePaidFallback = async () => {
    setApproving(true);
    const done = await attempt(engine.once("model_key.approve_paid_fallback", {}));
    setApproving(false);
    if (!done.ok) {
      toast(reason(done.error));
      return;
    }
    if (done.value instanceof AlreadyDone) void queries.invalidateQueries({ queryKey: MODEL_KEY });
    else queries.setQueryData(MODEL_KEY, done.value);
    askAgain?.run();
  };

  const showTryAgain = !described.held && askAgain !== null;
  const switchTo = async (other: CarryOn) => {
    setApproving(true);
    await other.run();
    setApproving(false);
  };
  const connects = described.planLimit && missing !== null;
  const showActions =
    showTryAgain ||
    described.languageSettings ||
    savedProvider !== null ||
    others.length > 0 ||
    connects;

  return (
    <div className="reply-error-card flex max-w-[560px] flex-col gap-2.5 rounded-sheet bg-paper px-[15px] py-[13px] shadow-[inset_0_0_0_1px_var(--color-hair)]">
      <div className="flex items-start gap-2.5">
        <span
          aria-hidden="true"
          className={
            described.held
              ? "mt-0.5 grid size-7 flex-none place-items-center rounded-[10px] bg-paper-3 text-ink-2"
              : "mt-0.5 grid size-7 flex-none place-items-center rounded-[10px] bg-warn-soft text-warn"
          }
        >
          <Icon name={described.held ? "info" : "alert"} size="xs" />
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <p className="m-0 text-meta leading-[1.35] font-medium text-ink">{described.title}</p>
          <p role="alert" className="m-0 text-faint leading-[1.45] text-ink-3">
            {described.summary}
          </p>
          {savedProvider && (
            <p className="m-0 text-faint leading-[1.45] text-ink-2">
              Atlas won't switch to your paid {savedProvider} API key without asking.
            </p>
          )}
          {described.detail && (
            <details className="group/err mt-0.5">
              <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-faint text-ink-3 select-none hover:text-ink [&::-webkit-details-marker]:hidden">
                <span>Details</span>
                <Icon
                  name="down"
                  size="xs"
                  className="transition-transform duration-150 group-open/err:rotate-180"
                />
              </summary>
              <p className="mt-1.5 mb-0 rounded-[6px] bg-paper-3 px-2.5 py-2 text-faint leading-[1.45] text-ink-3 [overflow-wrap:anywhere]">
                {described.detail}
              </p>
            </details>
          )}
        </div>
      </div>
      {showActions && (
        <div className="flex flex-wrap items-center gap-2 pl-[38px]">
          {others.map((other, index) => (
            <Button
              key={other.label}
              size="sm"
              variant={index === 0 ? "primary" : "quiet"}
              disabled={approving || Boolean(askAgain?.disabled)}
              onClick={() => void switchTo(other)}
            >
              {other.label}
            </Button>
          ))}
          {savedProvider && (
            <Button
              size="sm"
              variant="primary"
              disabled={approving || Boolean(askAgain?.disabled)}
              onClick={() => void approvePaidFallback()}
            >
              {approving ? "Switching…" : `Use ${savedProvider} API key`}
            </Button>
          )}
          {showTryAgain && (
            <Button
              size="sm"
              variant={savedProvider || others.length > 0 ? "quiet" : "primary"}
              disabled={approving || askAgain.disabled}
              onClick={askAgain.run}
            >
              <Icon name="undo" size="xs" />
              Try again
            </Button>
          )}
          {connects && (
            <Button
              size="sm"
              variant="quiet"
              onClick={() => navigator.go("settings", { tab: "model" })}
            >
              Add {PLAN_NAME[missing]} as a backup
            </Button>
          )}
          {described.languageSettings && (
            <Button
              size="sm"
              variant="quiet"
              onClick={() => navigator.go("settings", { tab: "model" })}
            >
              Language settings
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
