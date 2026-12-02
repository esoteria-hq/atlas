// A stuck card (GLOSSARY: Stuck card): the work can't go on: Paused in the dark-red pill at the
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
// way, with Continue or Take over. With a self-hosted Atlas browsing in its own Chrome on the
// user's computer, Take over is Show Atlas's browser (`placeWords`), which does the same.
import { answerOf } from "../../api";
import { useStore } from "@nanostores/react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import type {
  ExecutionCard,
  McpConnectionView,
  StuckFix,
  TaskView,
} from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { useConnectors } from "../../api/connectors";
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
import { TaskDetails } from "./TaskDetails";
import { STOP_BRINGING, useCardAttention } from "./use-card-attention";
import { useCardRequest } from "./use-card-request";
import "../screen/screen.css";

/** The fix a stuck card offers: the engine's, or Continue for a check-in or a held budget. */
export type Fix = StuckFix | "continue";

const FIX_WORD: Record<Fix, string> = {
  connect: "Connect",
  take_over: "Take over",
  try_again: "Try again",
  continue: "Continue",
};

/** What the top line calls a card waiting on each fix (never "Paused", which its pill says): what
 * the user is asked for. Every fix has words, so the line is never a lone icon (live 2026-11-07). */
const FIX_KIND: Record<Exclude<Fix, "connect">, string> = {
  take_over: "Sign-in",
  try_again: "Retry",
  continue: "Check-in",
};

/** The app a card stuck on custom connections names: no app's tile holds them. */
const CUSTOM = "custom_mcp";

/** What the card's top line calls it: what the user does. An app they have a connection to (or
 * whose own connection raised the card, or a custom connection that is lost) is reconnected, one
 * never connected is connected; any other fix by its own words (`FIX_KIND`). */
function useKind(work: ExecutionCard, fix: Fix): string {
  const connectors = useConnectors().data?.connectors;
  const customs = useCustomMcp().data?.connections ?? [];
  if (fix !== "connect") return FIX_KIND[fix];
  const app = connectors?.find((each) => (each.connector ?? each.id) === work.stuck_connector);
  const had =
    work.origin.kind === "connection" ||
    app?.status === "on" ||
    app?.status === "need" ||
    (work.stuck_connector === CUSTOM && customs.some(customLost));
  return had ? CARD_KIND.reconnect : CARD_KIND.connect;
}

/** What a stuck card's Connect opens on Connectors: for a lost connection's own card, that
 * connection (one of two accounts of an app, or a custom connection); for a card stuck on custom
 * connections, the lost one when only one is; else its app's tile. */
function connectsTo(
  work: ExecutionCard,
  customs: readonly McpConnectionView[],
): string | undefined {
  if (work.origin.kind === "connection") return work.origin.id;
  if (work.stuck_connector !== CUSTOM) return work.stuck_connector ?? undefined;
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
  /** The task stuck: the work's own for its stuck card, else the follow-up's or helper's that
   * waits. */
  task: TaskView;
  /** What happened before the work got stuck, in Atlas's words: its own stuck card's only. */
  happened?: string | null;
  /** Why the work can't go on, or what the fix lets Atlas finish, in Atlas's words; for a sign-in,
   * worded by where Atlas browses. */
  reason: string | ((place: PlaceWords) => string);
  /** Every stuck card has one: the engine's, or Continue on a task's own pause. */
  fix: Fix;
}) {
  const attention = useCardAttention(work);
  const act = useFix(work, task);
  const kind = useKind(work, fix);
  const { holder, browser } = useStore(act.screen.$screen);
  const place = placeWords(browser);
  const reason = typeof given === "function" ? given(place) : given;
  const paused = { tone: "stopped", word: CARD_KIND.stuck, why: reason } as const;
  // Its first line says what Atlas needs and why, which its main key does; the reason and what
  // happened fold under Details (store.stuck_needs; live 2026-11-07 four paragraphs led).
  const need = reason === work.stuck_reason ? (work.stuck_need ?? reason) : reason;
  const folded = need === reason ? null : reason;
  // While the rep holds the cloud computer, its Screen's Hand back is the card's next step.
  const holding = holder === "user";
  // Opened by the user (a row, "Show me"), it holds the light as a picked card does (R75); by
  // arrival, CardFrame lights it itself.
  const picked = useStore($target) === task.id;
  // The printed word is the main key's word (R71): "Reconnect" on a key labelled Reconnect, "Show
  // Atlas's browser" on Take over's key with Atlas's Chrome.
  const fixWord = fix === "connect" ? kind : fix === "take_over" ? place.takeOver : FIX_WORD[fix];
  const runFix = () => act.run(fix);
  // The older word stays heard, unprinted, with the same run: nobody who says "Connect" to a
  // Reconnect key, or "Take over" to Show Atlas's browser, is ignored.
  useSaid(
    (fix === "connect" || fix === "take_over") && fixWord !== FIX_WORD[fix]
      ? [{ words: FIX_WORD[fix], run: runFix, doing: fixWord }]
      : [],
  );
  return (
    <CardFrame id={task.id} label={work.title} book={workBookOf(work)} lit={picked}>
      <CardHead
        icon={fix === "connect" ? "plug" : "info"}
        kind={kind}
        from={work}
        tag={<CardStatePill state={paused} worth={workPillWorth(work)} />}
      />
      <CardHeading>{work.title}</CardHeading>
      <CardWhy state={{ ...paused, why: need }} />
      {(folded || happened) && (
        // Details sits at the foot's left, before the cue, as on an approval card (R83).
        <CardFolded>
          {folded && <p className="m-0 whitespace-pre-wrap [overflow-wrap:anywhere]">{folded}</p>}
          {happened && <Markdown text={withoutMedia(happened)} />}
        </CardFolded>
      )}
      {fix === "take_over" && <ScreenPane engine={act.engine} screen={act.screen} />}
      <TaskDetails work={work} />
      {/* Said as clicked (ESO-101): its fix and Not now, so voice reaches every kind of card. */}
      <CardFoot
        lit
        say={[
          ...(fix === "take_over" && holding
            ? []
            : [{ words: fixWord, run: runFix, doing: fixWord }]),
          { words: "Not now", run: attention.notNow, doing: "Setting it aside" },
        ]}
      >
        <CardMore
          items={
            work.own_work
              ? [{ label: STOP_BRINGING, run: attention.stopBringing, disabled: attention.busy }]
              : []
          }
        />
        <Button size="sm" variant="ghost" disabled={attention.busy} onClick={attention.notNow}>
          Not now
        </Button>
        {/* Stop says what it does here: Atlas stops this work (the user, 2026-11-06). */}
        <Button size="sm" variant="ghost" disabled={attention.busy} onClick={attention.dismiss}>
          Stop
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

/** Each stuck card's own Screen by its task, kept while the user holds the computer so the card can
 * close and open again without losing it. */
const HELD = new Map<string, Screen>();

/** Carrying out a fix; the card's own Screen for Take over (a protected sign-in belongs
 * to its own card only). */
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
      // A computer the user holds stays theirs when the card closes (Needs you shows one card
      // open at a time): opening the card again shows it with its Hand back.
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
      await refresh();
    }, failed);
  const run = (fix: Fix) => {
    if (fix === "connect") return nav.go("connectors", { id: connectsTo(work, customs) });
    if (fix === "take_over") {
      screen.signIn(task.session_id);
      return void screen.takeOver(true);
    }
    void request(
      async () =>
        (await engine.once("task.continue", { task_id: task.id }).then(answerOf)).accepted,
      "Atlas couldn't carry the work on.",
    );
  };
  return { engine, screen, busy, problem, run };
}
