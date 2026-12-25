// One press that decides a card group, owned by the window: the group's card and Needs you's
// toolbar show and undo the same countdown, and leaving the page neither loses nor repeats it. When
// the Undo runs out the cards are read again, and what goes is what the user saw, or nothing.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import type { ApprovalCard } from "../../contract/generated";
import { EngineError, NotSentError } from "../../shared/engine-answers";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "../api/engine-context";
import { toast } from "../components/toast";
import { type Cancel, after } from "../lib/timers";
import { draftSubmission } from "./card-drafts";
import { dropUndo, pushUndo } from "./undo";
import { $heard } from "./voice";

interface GroupPress {
  engine: EngineClient;
  phase: "held" | "going";
  decision: "approve" | "dismiss";
  count: number;
  at: number;
  waitMs: number;
  /** Ends the countdown and what listens beside it. */
  stop: Cancel;
}

interface GroupPressAsk {
  decision: "approve" | "dismiss";
  /** The cards the press decides, all of one group, as the user sees them now. */
  cards: readonly ApprovalCard[];
  /** The key's words, which ⌘Z says it takes back. */
  label: string;
  waitMs: number;
  onDecided: (cards: ApprovalCard[]) => void;
}

/** The presses under way, by group. */
export const $groupPresses = atom<Readonly<Record<string, GroupPress>>>({});

const OUT_OF_REACH = "Atlas was out of reach, so nothing was sent. Press it again to send.";
const CHANGED = "One of them changed while this waited, so nothing was sent. Check them again.";
const WENT = "They were already sent.";
const SOME_WENT =
  "Some of them were already sent, so this press sent nothing more. Check the rest.";
const UNSURE = "Some may have been sent: check them before you send again.";
const ON_ITS_OWN = "You're sending one of them on its own, so the rest weren't sent.";
const ALREADY_GOING = "One of them is already on its way. Send the rest once it has gone.";
const NOTHING_SENT = "Nothing was sent.";
/** How long a warning against sending twice stays up. */
const UNSURE_MS = 10_000;

/** The user has edits of their own on the card, kept in this window and not yet on it. */
export const hasOwnEdits = (card: ApprovalCard): boolean =>
  !!draftSubmission({ id: card.id, revision: card.content_revision ?? 1 }).snapshot;

/** The user's own yes on the card alone is counting down. */
const goesAlone = (id: string) => $heard.get()[id]?.verb === "approve";

const gone = (card: ApprovalCard | undefined) =>
  card?.status === "sending" || card?.status === "sent";

/** `now` is still the card the user pressed for: waiting, as they read it, under the same rules. */
function asPressed(pressed: ApprovalCard, now: ApprovalCard | undefined): boolean {
  return (
    now?.status === "pending" &&
    now.group === pressed.group &&
    now.content_revision === pressed.content_revision &&
    !!now.click_only === !!pressed.click_only &&
    !!now.review_problem === !!pressed.review_problem &&
    !!now.paused_by_rule === !!pressed.paused_by_rule &&
    !hasOwnEdits(now)
  );
}

function set(group: string, press: GroupPress | null): void {
  const { [group]: _, ...rest } = $groupPresses.get();
  $groupPresses.set(press ? { ...rest, [group]: press } : rest);
}

function end(group: string): void {
  $groupPresses.get()[group]?.stop();
  dropUndo(`group:${group}`);
  set(group, null);
}

/** Starts the press; one already under way for the group is the user's only one. */
function start(engine: EngineClient, group: string, ask: GroupPressAsk): void {
  if ($groupPresses.get()[group]) return;
  if (ask.decision === "approve" && ask.cards.some((card) => goesAlone(card.id))) {
    toast(ALREADY_GOING);
    return;
  }
  const at = Date.now();
  const { decision, waitMs } = ask;
  const held = { engine, decision, count: ask.cards.length, at, waitMs };
  if (waitMs <= 0) {
    set(group, { ...held, phase: "going", stop: () => {} });
    void go(engine, group, ask);
    return;
  }
  const timer = after(waitMs, () => {
    $groupPresses.get()[group]?.stop();
    dropUndo(`group:${group}`);
    set(group, { ...held, phase: "going", stop: () => {} });
    void go(engine, group, ask);
  });
  const unlisten = engine.onState((state) => {
    if (state === "open") return;
    end(group);
    toast(OUT_OF_REACH);
  });
  // Any other answer to one of them is told as the cards are read again.
  const unheard = $heard.listen(() => {
    if (!ask.cards.some((card) => goesAlone(card.id))) return;
    end(group);
    toast(ON_ITS_OWN);
  });
  const stop = () => {
    timer();
    unlisten();
    unheard();
  };
  set(group, { ...held, phase: "held", stop });
  pushUndo({
    key: `group:${group}`,
    label: ask.label,
    until: at + waitMs,
    undo: () => end(group),
  });
}

/** Why the cards can't go as pressed, read from the engine now; null when they can. */
async function heldBack(engine: EngineClient, cards: readonly ApprovalCard[]) {
  const listed = (await engine.request("approval.list", { include_recent: true })).cards;
  const now = new Map(listed.map((card) => [card.id, card]));
  if (cards.every((card) => asPressed(card, now.get(card.id)))) return null;
  if (cards.some((card) => now.get(card.id)?.status === "unknown")) return UNSURE;
  if (cards.every((card) => gone(now.get(card.id)))) return WENT;
  return cards.some((card) => gone(now.get(card.id))) ? SOME_WENT : CHANGED;
}

async function go(engine: EngineClient, group: string, ask: GroupPressAsk): Promise<void> {
  let asked = false;
  try {
    const why = ask.decision === "approve" ? await heldBack(engine, ask.cards) : null;
    if (why) return void toast(why, why === UNSURE ? { ms: UNSURE_MS } : {});
    asked = true;
    const { cards, left } = await engine.request("approval.decide_all", {
      cards: ask.cards.map((card) => ({
        approval_id: card.id,
        ...(card.content_revision !== undefined
          ? { expected_revision: card.content_revision }
          : {}),
      })),
      decision: ask.decision,
      decision_id: crypto.randomUUID(),
    });
    ask.onDecided(cards);
    if (left.length)
      toast(
        `${left.length} of them ${left.length === 1 ? "is" : "are"} still waiting: ${left[0]?.problem ?? ""}`,
      );
  } catch (error) {
    const words = error instanceof Error ? error.message : String(error);
    // No answer came back: the engine may have sent some of them before the line went.
    const unanswered =
      error instanceof EngineError && error.code === null && !(error instanceof NotSentError);
    const unsure = asked && ask.decision === "approve" && unanswered;
    if (unsure) toast(`${words} ${UNSURE}`, { ms: UNSURE_MS });
    else toast(asked ? words : `${words} ${NOTHING_SENT}`);
  } finally {
    set(group, null);
  }
}

/** A group's press as any place that offers it shows it. */
export function useGroupPress(group: string | null) {
  const engine = useEngine();
  const found = useStore($groupPresses)[group ?? ""];
  const mine = found?.engine === engine ? found : undefined;
  return {
    press: (ask: GroupPressAsk) => {
      if (group) start(engine, group, ask);
    },
    held: mine?.phase === "held" ? mine : null,
    going: mine?.phase === "going",
    undo: () => {
      if (group) end(group);
    },
  };
}
