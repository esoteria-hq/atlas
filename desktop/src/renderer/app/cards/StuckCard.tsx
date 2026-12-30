// A stuck card: the work can't go on: Paused in the dark-red pill at the
// right of its top line, why or what the fix lets Atlas finish on one line under its heading, in
// Atlas's words (never a wait code; the rest under Details), what happened, and Not now, Dismiss and
// the one fix the engine can carry out, rightmost. Its kind names what the user is asked for, never
// "Stuck" or "Paused" (its pill says that): Reconnect for an app that stopped working, Connect for
// one never connected, Sign-in, Retry or Check-in for the others.
// Connect opens that connector's own steps on Connectors, and once connected the work goes on by
// itself; Take over hands the user the card's own cloud computer, whose every Hand back
// carries the work on; Try again and Continue go on (`task.continue` on the task stuck: the
// card's own work, or the task that checks in); Not now sets it aside, and Dismiss stops the work
// (a card with no run of its own stops being raised) and takes the card off for good (What Atlas
// did brings it back), so the card has no Stop of its own. A check-in or a sign-in reads the same
// way, with Continue or Take over.
import { answerOf } from "../../api";
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import type {
  ExecutionCard,
  ExecutionListResult,
  McpConnectionView,
  StuckFix,
  TaskView,
} from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { connectorId, useConnectors } from "../../api/connectors";
import { customLost, useCustomMcp } from "../../api/custom-mcp";
import { EXECUTIONS } from "../../api/executions";
import {
  CARD_KIND,
  CardFolded,
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
  CardStatePill,
  CardWhy,
} from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { useSaid } from "../../components/say";
import { withoutMedia } from "../../components/media-lines";
import { CardMore } from "../../components/card-more";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { $target } from "../../store/voice";
import { createScreen, type Screen } from "../../store/screen";
import { createSidePane } from "../../store/side-pane";
import { workBookOf, workPillWorth } from "../approvals/CategoryTag";
import { type PlaceWords, placeWords, ScreenPane } from "../screen";
import { stuckIcon } from "./stuck-icon";
import { AppLogo } from "../approvals/app-logo";
import { workLogo } from "./result-mark";
import { TaskDetails } from "./TaskDetails";
import { STOP_BRINGING, STOP_TASK, useCardAttention } from "./use-card-attention";
import { useCardRequest } from "./use-card-request";
import "../screen/screen.css";

export type Fix = StuckFix | "continue";

const FIX_WORD: Record<Fix, string> = {
  connect: "Connect",
  take_over: "Take over",
  try_again: "Try again",
  continue: "Continue",
};

const FIX_KIND: Record<Exclude<Fix, "connect">, string> = {
  take_over: "Sign-in",
  try_again: "Retry",
  continue: "Check-in",
};

const CUSTOM = "custom_mcp";

function useKind(work: ExecutionCard, fix: Fix): string {
  const connectors = useConnectors().data?.connectors;
  const customs = useCustomMcp().data?.connections ?? [];
  if (fix !== "connect") return FIX_KIND[fix];
  const connector = work.stuck?.fix === "connect" ? work.stuck.connector : null;
  const app = connectors?.find((each) => connectorId(each) === connector);
  const had =
    work.origin.kind === "connection" ||
    app?.status === "on" ||
    app?.status === "need" ||
    (connector === CUSTOM && customs.some(customLost));
  return had ? CARD_KIND.reconnect : CARD_KIND.connect;
}

function connectsTo(
  work: ExecutionCard,
  customs: readonly McpConnectionView[],
): string | undefined {
  if (work.origin.kind === "connection") return work.origin.id;
  const connector = work.stuck?.fix === "connect" ? work.stuck.connector : null;
  if (connector !== CUSTOM) return connector ?? undefined;
  const lost = customs.filter(customLost);
  return lost.length === 1 ? lost[0]?.id : undefined;
}

export function StuckCard({
  work,
  task,
  happened,
  reason: given,
  fix,
}: {
  work: ExecutionCard;
  task: TaskView;
  happened?: string | null | undefined;
  reason: string | ((place: PlaceWords) => string);
  fix: Fix;
}) {
  const attention = useCardAttention(work);
  const act = useFix(work, task);
  const kind = useKind(work, fix);
  const { holder, browser } = useStore(act.screen.$screen);
  const logo = workLogo(work);
  const place = placeWords(browser);
  const reason = typeof given === "function" ? given(place) : given;
  const paused = { tone: "stopped", word: CARD_KIND.stuck, why: reason } as const;
  const need = reason === work.stuck?.reason ? (work.stuck.need ?? reason) : reason;
  const folded = need === reason ? null : reason;
  const holding = holder === "user";
  const picked = useStore($target) === task.id;
  const fixWord = fix === "connect" ? kind : fix === "take_over" ? place.takeOver : FIX_WORD[fix];
  const runFix = () => act.run(fix);
  useSaid(
    (fix === "connect" || fix === "take_over") && fixWord !== FIX_WORD[fix]
      ? [{ words: FIX_WORD[fix], run: runFix, doing: fixWord }]
      : [],
  );
  return (
    <CardFrame id={task.id} label={work.title} book={workBookOf(work)} lit={picked}>
      <CardHead
        icon={stuckIcon(fix, task.wait_reason)}
        mark={logo ? <AppLogo id={logo} className="size-5" /> : undefined}
        kind={kind}
        from={work}
        tag={<CardStatePill state={paused} worth={workPillWorth(work)} />}
      />
      <CardHeading>{work.title}</CardHeading>
      <CardWhy state={{ ...paused, why: need }} />
      {(folded || happened) && (
        <CardFolded>
          {folded && <p className="m-0 whitespace-pre-wrap [overflow-wrap:anywhere]">{folded}</p>}
          {happened && <Markdown text={withoutMedia(happened)} />}
        </CardFolded>
      )}
      {fix === "take_over" && <ScreenPane engine={act.engine} screen={act.screen} />}
      <TaskDetails work={work} />
      <CardFoot
        lit
        menu={
          <CardMore
            align="start"
            items={[
              { label: STOP_TASK, run: attention.stopWork, disabled: attention.busy },
              ...(work.own_work
                ? [{ label: STOP_BRINGING, run: attention.stopBringing, disabled: attention.busy }]
                : []),
            ]}
          />
        }
        say={[
          ...(fix === "take_over" && holding
            ? []
            : [{ words: fixWord, run: runFix, doing: fixWord }]),
          { words: "Not now", run: attention.notNow, doing: "Setting it aside" },
        ]}
      >
        <Button size="sm" variant="ghost" disabled={attention.busy} onClick={attention.notNow}>
          Not now
        </Button>
        {!(fix === "take_over" && holding) && (
          <CardMainKey disabled={act.busy} onClick={() => act.run(fix)}>
            {fix === "connect" && <Icon name="plug" size="s" />}
            {fixWord}
          </CardMainKey>
        )}
      </CardFoot>
      {(act.problem ?? attention.problem) && (
        <CardProblem>{act.problem ?? attention.problem}</CardProblem>
      )}
    </CardFrame>
  );
}

const HELD = new Map<string, Screen>();

function useFix(work: ExecutionCard, task: TaskView) {
  const engine = useEngine();
  const nav = useNavigator();
  const queries = useQueryClient();
  const customs = useCustomMcp().data?.connections ?? [];
  const [screen] = useState<Screen>(() => {
    const kept = HELD.get(task.id);
    if (kept) return kept;
    const made = createScreen(engine, createSidePane());
    HELD.set(task.id, made);
    return made;
  });
  useEffect(() => {
    HELD.set(task.id, screen);
    screen.follow(task.session_id);
    return () => {
      if (screen.$screen.get().holder === "user") return;
      HELD.delete(task.id);
      screen.follow(null);
    };
  }, [screen, task.id, task.session_id]);
  // Stopped as the card goes, and started again if React shows it again (strict mode).
  useEffect(() => {
    screen.start();
    return () => screen.stop();
  }, [screen]);
  const card = useCardRequest();
  const { busy, problem } = card;
  const refresh = () =>
    Promise.all([
      queries.invalidateQueries({ queryKey: EXECUTIONS }),
      queries.invalidateQueries({ queryKey: ["durable-tasks"] }),
    ]);
  const request = (go: () => Promise<boolean>, failed: string) =>
    card.request(async () => {
      if (!(await go())) throw new Error("It changed in the meantime. Look again.");
      queries.setQueryData<ExecutionListResult>(EXECUTIONS, (now) =>
        now
          ? {
              ...now,
              cards: now.cards.map((each) =>
                each.id === work.id ? { ...each, stuck_reason: null, needs_you: false } : each,
              ),
            }
          : now,
      );
      void refresh();
    }, failed);
  const run = (fix: Fix) => {
    if (fix === "connect") {
      const id = connectsTo(work, customs);
      return nav.go("connectors", id !== undefined ? { id } : undefined);
    }
    if (fix === "take_over") {
      screen.signIn(task.session_id);
      void card.request(async () => {
        await screen.takeOver(true);
      }, "Atlas couldn't hand over the browser.");
      return;
    }
    void request(
      async () =>
        (await engine.once("task.continue", { task_id: task.id }).then(answerOf)).accepted,
      "Atlas couldn't carry the work on.",
    );
  };
  return { engine, screen, busy, problem, run };
}
