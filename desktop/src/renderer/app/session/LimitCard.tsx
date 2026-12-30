// A chat whose turn waits out a plan's limit: when that resets, and each way to go on sooner in one
// press. The turn keeps what it had done, so whoever carries it on starts from there.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useStore } from "@nanostores/react";
import { type ReactNode, useState } from "react";
import type {
  PlanLimitWaitView,
  PlanUsageView,
  SubscriptionName,
  TaskView,
} from "../../../contract/generated";
import { AlreadyDone, reason } from "../../../shared/engine-client";
import { useCodeHarnesses, useCodeSession, useCodeSessionUpdate } from "../../api/code-sessions";
import { useEngine } from "../../api/engine-context";
import { MODEL_KEY, modelKeyQuery, programsQuery } from "../../api/model-key";
import {
  isUsedUp,
  PLAN_NAME,
  PLAN_OF_PROGRAM,
  planNamed,
  planOfModel,
  usePlanUsage,
} from "../../api/plan-usage";
import {
  CARD_KIND,
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
  CardStatePill,
} from "../../components/card-frame";
import { Button } from "../../components/ui/button";
import { resetWords } from "../../lib/ai-change-words";
import { attempt } from "../../lib/attempt";
import { useNow } from "../../lib/use-now";
import { cap } from "../../lib/words";
import { useNavigator } from "../../store/nav";
import { useChatStores } from "./chat-context";
import { useSessionId } from "./FileCards";

/** The coding programs a chat may be handed to, the best known first; Atlas's runs on any model. */
const HANDED_TO = ["claude_code", "codex", "antigravity", "atlas"];
const MOST_OFFERED = 2;

interface Way {
  readonly label: string;
  readonly go: () => Promise<unknown>;
}

const taken = async (sent: Promise<unknown>) => {
  const answer = await sent;
  if (answer instanceof AlreadyDone || typeof answer !== "object" || answer === null) return;
  if ("accepted" in answer && answer.accepted === false)
    throw new Error("It changed in the meantime. Try again.");
};

/** The other coding programs on this computer with room. The chat's own turn goes on by itself once
 * it is switched, and the next program is told all that was done. */
function useOtherPrograms(sessionId: string | null, harness: string | null): readonly Way[] {
  const update = useCodeSessionUpdate();
  const offered = harness !== null;
  const installed = useCodeHarnesses(sessionId, offered).data ?? [];
  const plans = usePlanUsage(["claude", "chatgpt", "gemini"], offered)?.plans;
  // Offered only once it is known which has room.
  if (!sessionId || harness === null || !plans) return [];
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
      go: () => update.mutateAsync({ session_id: sessionId, harness: each.id }),
    }));
}

/** What else a chat can answer on: the user's other plan, their own key, or a plan to add. */
function useOtherAnswers(task: TaskView, limited: string, asked: boolean) {
  const engine = useEngine();
  const queries = useQueryClient();
  const navigator = useNavigator();
  const { chat } = useChatStores();
  const { modelOverride, effortOverride } = useStore(chat.$chat);
  const shown = useQuery({ ...modelKeyQuery(engine), enabled: asked }).data;
  const plans = usePlanUsage([], asked)?.plans ?? [];
  if (!asked || !shown) return { ways: [], keyName: null, add: null };

  const primary = shown.subscription?.name ?? null;
  const backup = shown.waterfall?.backup ?? null;
  /** The model the user chose for that plan, else the one its own program suggests. */
  const modelOn = async (name: SubscriptionName): Promise<string | null> => {
    if (name === primary) return null;
    if (backup?.model) return backup.model;
    const program = (await queries.fetchQuery(programsQuery(engine)))[name];
    const choices = program.model_choices ?? [];
    const picked = choices.find((each) => each.recommended)?.name ?? program.models?.[0];
    if (!picked) throw new Error(`Pick a ${PLAN_NAME[name]} model under the message box.`);
    return picked;
  };
  const ways: Way[] = plans
    .filter((plan: PlanUsageView) => PLAN_NAME[plan.name] !== limited && !isUsedUp(plan))
    .flatMap((plan) => {
      const { name } = plan;
      if (name === "gemini") return [];
      return [
        {
          label: `Carry on with ${PLAN_NAME[name]}`,
          go: async () => {
            // Already the chat's own choice, so choosing it again would change nothing.
            if (name === primary && modelOverride === null)
              return engine.once("task.continue", { task_id: task.id });
            if (await chat.setModel(await modelOn(name), effortOverride)) return null;
            throw new Error(`Atlas couldn't switch to ${PLAN_NAME[name]}. Try again.`);
          },
        },
      ];
    });
  // A chat the user put on a plan stays on it: their key's model is theirs to pick for it.
  const free = planOfModel(modelOverride) === null;
  const keyName =
    primary && shown.provider && !shown.refused && free
      ? (shown.providers.find((each) => each.name === shown.provider)?.shown ?? shown.provider)
      : null;
  if (keyName)
    ways.push({
      label: `Use ${keyName} API key`,
      go: async () => {
        const done = await engine.once("model_key.approve_paid_fallback", { task_id: task.id });
        if (done instanceof AlreadyDone) void queries.invalidateQueries({ queryKey: MODEL_KEY });
        else queries.setQueryData(MODEL_KEY, done);
      },
    });
  const missing = primary && !backup ? (primary === "claude" ? "chatgpt" : "claude") : null;
  const add = missing && {
    label: `Add ${PLAN_NAME[missing]} as a backup`,
    go: () => navigator.go("settings", { tab: "model" }),
  };
  return { ways, keyName, add };
}

export function LimitCard({
  task,
  waits,
  refresh,
}: {
  task: TaskView;
  waits: PlanLimitWaitView;
  refresh: () => void;
}) {
  const engine = useEngine();
  const now = useNow(60_000);
  const sessionId = useSessionId();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const bound = useCodeSession(sessionId);
  const program = bound.data && (bound.data.harness || "atlas") !== "atlas";
  const programs = useOtherPrograms(sessionId, program ? (bound.data?.harness ?? null) : null);
  const answers = useOtherAnswers(task, waits.plan, bound.isFetched && !program);
  const act = async (go: () => Promise<unknown>) => {
    setBusy(true);
    setProblem(null);
    const done = await attempt(taken(go()));
    if (done.ok) refresh();
    else setProblem(reason(done.error));
    setBusy(false);
  };

  const task_id = task.id;
  const heading = `${cap(waits.plan)} is at its limit`;
  const resets = waits.resets_at !== null ? resetWords(waits.resets_at, now) : null;
  const byItself = waits.goes_on_at !== null;
  const wait: Way | null =
    resets && !byItself
      ? {
          label: `Wait until ${resets}`,
          go: () => engine.once("task.go_on_at_reset", { task_id }),
        }
      : null;
  const others = [...programs, ...answers.ways];
  // The one main key is the user's next move; a turn that goes on by itself needs none of them.
  const ways = [...others, ...(wait ? [wait] : [])];
  const main = byItself ? undefined : ways[0];
  const rest = ways.filter((way) => way !== main).reverse();

  return (
    <CardFrame id={task.id} label={heading} compact>
      <CardHead
        icon="gauge"
        kind={CARD_KIND.limit}
        tag={<CardStatePill state={{ word: byItself ? "Waiting" : "Paused", tone: "stopped" }} />}
        plain
        title={<CardHeading>{heading}</CardHeading>}
      />
      <div className="flex flex-col gap-0.5">
        <p className="m-0 text-meta text-ink-2">{limitWords(waits, resets)}</p>
        {answers.keyName && (
          <p className="m-0 text-meta text-ink-3">
            Your {answers.keyName} API key costs money, so Atlas asks before it uses it.
          </p>
        )}
      </div>
      {problem && <CardProblem>{problem}</CardProblem>}
      <CardFoot>
        <Quiet busy={busy} onPress={() => void act(() => engine.once("task.stop", { task_id }))}>
          Stop
        </Quiet>
        <Quiet
          busy={busy}
          onPress={() => void act(() => engine.once("task.continue", { task_id }))}
        >
          Try now
        </Quiet>
        {answers.add && (
          <Button size="sm" variant="quiet" onClick={answers.add.go}>
            {answers.add.label}
          </Button>
        )}
        {rest.map((way) => (
          <Button
            key={way.label}
            size="sm"
            variant="quiet"
            disabled={busy}
            onClick={() => void act(way.go)}
          >
            {way.label}
          </Button>
        ))}
        {main && (
          <CardMainKey disabled={busy} onClick={() => void act(main.go)}>
            {main.label}
          </CardMainKey>
        )}
      </CardFoot>
    </CardFrame>
  );
}

function Quiet({
  busy,
  onPress,
  children,
}: {
  busy: boolean;
  onPress: () => void;
  children: ReactNode;
}) {
  return (
    <Button size="sm" variant="ghost" disabled={busy} onClick={onPress}>
      {children}
    </Button>
  );
}

function limitWords(waits: PlanLimitWaitView, resets: string | null): string {
  if (resets === null) return "It didn't say when it resets. What Atlas has done so far is kept.";
  return waits.goes_on_at !== null
    ? `It resets ${resets}, and Atlas carries on from here by itself.`
    : `It resets ${resets}. What Atlas has done so far is kept.`;
}
