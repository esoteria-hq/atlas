// What is off the tray's queue though it is still listed. A tile flicked away with a yes waits out
// its Undo in the place it left. The open card said yes to, and the question answered on it, go at
// once, and a note with Undo says so for as long as each can be taken back. The send is the pressed
// one every card has (`press`, `finishOffScreen`), counted here, where no card shows it, so it goes
// no sooner, and leaving the page changes nothing.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import type { ApprovalCard, ExecutionCard } from "../../../contract/generated";
import { doing } from "../../../shared/card-outcome";
import { liveTasks, needingCardsOf, waitsOnRep } from "../../api/executions";
import { shortTitle } from "../../api/need-title";
import type { Need } from "../../api/needs";
import { dismissToast, toast } from "../../components/toast";
import { after } from "../../lib/timers";
import type { Approvals } from "../../store/approvals";
import type { CardPart } from "../../store/chat";
import {
  $questionAnswers,
  forgetQuestionAnswer,
  sendQuestionAnswer,
} from "../../store/question-answers";
import { $groupPresses } from "../../store/group-press";
import { dropUndo, pushUndo } from "../../store/undo";
import {
  $heard,
  finishOffScreen,
  type Heard,
  press,
  spokenOf,
  undoFor,
  undoHeard,
} from "../../store/voice";
import type { GroupSend } from "../approvals/decide-context";
import { openAgain } from "./tray-motion";

/** `noted`: it left no place of its own on the tray; the note is where it is taken back. */
interface Off {
  readonly heard: Heard;
  readonly noted: boolean;
}
const $flown = atom<Readonly<Record<string, Off>>>({});

/** The card's yes was pressed: while it can still be taken back it stands off the queue, and it is
 * counted here, since a card that leaves as it is pressed never starts its own countdown. */
export function flyOff(cardId: string, commit?: (heard: Heard) => void): void {
  const heard = $heard.get()[cardId];
  if (heard?.verb !== "approve" || $flown.get()[cardId]?.heard === heard) return;
  $flown.set({ ...$flown.get(), [cardId]: { heard, noted: false } });
  finishOffScreen(heard, commit);
}

const pressYes = (card: ApprovalCard) =>
  press(card.id, "approve", card.yes_word || "Approve", undefined, card);

/** A tile's yes: this version of the card, sent as its own key sends it, after the same Undo. Once
 * that runs out `commit` sends it, or says why it can't go. */
export function sendOff(card: ApprovalCard, commit: () => void): void {
  pressYes(card);
  flyOff(card.id, commit);
}

export function bringBack(cardId: string): void {
  undoHeard(cardId);
  const { [cardId]: _back, ...rest } = $flown.get();
  $flown.set(rest);
}

/** A note that stands while something can still be taken back. It goes once nothing it speaks for
 * waits any more, however that came about: sent, undone from the menu, or let go. */
interface Note {
  readonly id: number;
  readonly undoKey: string | null;
  readonly heard: readonly Heard[];
}
const notes = new Set<Note>();
$heard.listen((now) => {
  for (const note of notes)
    if (!note.heard.some((one) => now[one.target] === one)) {
      notes.delete(note);
      if (note.undoKey) dropUndo(note.undoKey);
      dismissToast(note.id);
    }
});

function say(words: string, heard: readonly Heard[], wait: number, undo: () => void): void {
  if (wait <= 0) return;
  const id = toast(words, { ms: wait, action: { label: "Undo", onClick: undo } });
  // One alone has its own Undo in the menu (`hear`); several sent by one press go back by one.
  const undoKey =
    heard.length > 1
      ? pushUndo({ label: words.replace(/\.$/, ""), until: Date.now() + wait, undo })
      : null;
  notes.add({ id, undoKey, heard });
}

/** How long a note that says what didn't go stands: it has more to read. */
const DIDNT_GO_MS = 8_000;

function sayLeft(left: readonly { card: ApprovalCard; problem: string }[], of: number): void {
  const [first] = left;
  if (!first) return;
  const names = left.map(({ card }) => `“${shortTitle(card)}”`).join(", ");
  const words =
    of === 1
      ? `${names} is still waiting. ${first.problem}`
      : `${left.length} of ${of} ${left.length === 1 ? "is" : "are"} still waiting: ${names}. ${first.problem}`;
  toast(words, { ms: DIDNT_GO_MS });
}

/** These yeses go off the tray together, and one note takes them all back. Each is decided on its
 * own when its Undo runs out, as its card would decide it; what couldn't go is named, and waits. */
function leave(
  sent: readonly { card: ApprovalCard; heard: Heard }[],
  words: string,
  decided: Approvals["decided"],
): void {
  const [first] = sent;
  if (!first) return;
  const off = sent.map(({ card, heard }) => [card.id, { heard, noted: true }] as const);
  $flown.set({ ...$flown.get(), ...Object.fromEntries(off) });
  const ends: Promise<{ card: ApprovalCard; problem: string | null }>[] = [];
  for (const { card, heard } of sent)
    finishOffScreen(heard, ({ target, pressed, submission }) => {
      const said = decided(
        target,
        "approve",
        pressed ? "pressed" : "spoken",
        submission?.edits,
        submission?.reviewedCard?.content_revision ?? 1,
        undefined,
        submission?.draft,
        submission?.allowRecipients,
        spokenOf(heard),
      );
      ends.push(said.then((problem) => ({ card, problem })));
      if (ends.length < sent.length) return;
      void Promise.all(ends).then((all) =>
        sayLeft(
          all.flatMap(({ card, problem }) => (problem ? [{ card, problem }] : [])),
          all.length,
        ),
      );
    });
  say(
    words,
    sent.map(({ heard }) => heard),
    undoFor(first.heard),
    () => {
      for (const { card } of sent) bringBack(card.id);
      if (sent.length === 1) openAgain(`card:${first.card.id}`);
    },
  );
}

/** The open card was said yes to and can be taken back for a while: it goes now. False for a verb
 * that is no yes, or one that acts at once, which its card carries out. */
export function goesNow(card: ApprovalCard, heard: Heard, decided: Approvals["decided"]): boolean {
  if (heard.verb !== "approve" || undoFor(heard) <= 0) return false;
  leave([{ card, heard }], `${doing(card)} “${shortTitle(card)}”.`, decided);
  return true;
}

/** Several drafts, each sent as its own tile's yes is, under one note. */
export function sendTogether(
  cards: readonly ApprovalCard[],
  words: string,
  decided: Approvals["decided"],
): void {
  for (const card of cards) pressYes(card);
  const sent = cards.flatMap((card) => {
    const heard = $heard.get()[card.id];
    return heard ? [{ card, heard }] : [];
  });
  leave(sent, words, decided);
}

/** Whether a note already takes this yes back. */
export const useNoted = (): ((heard: Heard) => boolean) => {
  const flown = useStore($flown);
  return (heard) => {
    const off = flown[heard.target];
    return !!off?.noted && off.heard === heard;
  };
};

/** `flown`: the yes that waits out its Undo in its own place, or "going" until Atlas has it.
 * `answered`: gone from the tray, though it is still listed. */
export function useOffQueue(): {
  flown: (need: Need) => Heard | "going" | null;
  answered: (need: Need) => boolean;
} {
  const flown = useStore($flown);
  const heard = useStore($heard);
  const gone = useStore($answered);
  const presses = useStore($groupPresses);
  const answers = Object.values(useStore($questionAnswers));
  const offOf = ({ card, deciding }: CardPart): { as: Heard | "going"; noted: boolean } | null => {
    const off = flown[card.id];
    if (!off) return null;
    if (heard[card.id] === off.heard) return { as: off.heard, noted: off.noted };
    return deciding ? { as: "going", noted: off.noted } : null;
  };
  return {
    flown: (need) => {
      const off = need.from === "approval" && !need.group ? offOf(need.part) : null;
      return off && !off.noted ? off.as : null;
    },
    answered: (need) => {
      if (need.from === "approval")
        return (
          (need.group ?? [need.part]).every((part) => offOf(part)?.noted) ||
          (!!need.group && presses[need.part.card.group ?? ""]?.decision === "approve")
        );
      const seen = gone[need.work.id];
      return (
        !!seen &&
        answers.some(
          (one) =>
            one.heard === seen.by &&
            one.phase !== "failed" &&
            (one.phase !== "said" || seen.asIs === asIs(need.work)),
        )
      );
    },
  };
}

/** Work whose answer was given and that asks nothing more, as it stood when that was seen. Until
 * Atlas has the answer it stays off the queue; from then on, until it is listed any other way: what
 * it waits on next is asked anew. An answer that didn't go brings it back. */
const $answered = atom<Readonly<Record<string, { by: Heard; asIs: string }>>>({});
const asIs = ({ task }: ExecutionCard) => `${task.updated_at} ${task.status} ${task.wait_reason}`;

export function askedAllAnswered(work: ExecutionCard, by: Heard): void {
  $answered.set({ ...$answered.get(), [work.id]: { by, asIs: asIs(work) } });
}

/** The answer Atlas has taken to what this work asked, if it has. */
export function useAnswerTaken(work: ExecutionCard): Heard | null {
  const answers = Object.values(useStore($questionAnswers));
  const ids = new Set(liveTasks(work).map((task) => task.id));
  return answers.find((one) => one.phase === "said" && ids.has(one.answer.taskId))?.heard ?? null;
}

/** The answer Atlas suggested, given on the tile itself: it goes as one given on the card does. */
export function answerGiven(work: ExecutionCard, taskId: string, questionId: string | null): void {
  const given = Object.values($questionAnswers.get()).find(
    (one) =>
      one.phase === "held" && one.answer.taskId === taskId && one.answer.questionId === questionId,
  );
  if (given) answerGoes(work, given.heard, 0);
}

/** The one thing `work` asks was answered on its open card and can be taken back for a while: the
 * card goes, at once or, answered by a letter, after `wait`, since the next letter may show it
 * was a sentence's first and take it back. Work that asks more keeps its cards for the rest. */
export function answerGoes(work: ExecutionCard, heard: Heard, wait: number): void {
  const { target } = heard;
  const task = $questionAnswers.get()[target]?.answer.taskId;
  const waits = liveTasks(work).filter((one) => waitsOnRep(one, work));
  const more =
    waits.length !== 1 || needingCardsOf(work).length !== 1 || !!work.secure_forms?.length;
  if (more || waits[0]?.id !== task || undoFor(heard) <= wait) return;
  if (wait > 0) return void after(wait, () => goes());
  goes();

  function goes() {
    if ($heard.get()[target] !== heard) return;
    askedAllAnswered(work, heard);
    finishOffScreen(heard, () => void sendQuestionAnswer(target));
    const left = heard.at + undoFor(heard) - Date.now();
    say(`Telling Atlas “${heard.words.split("\n").join(", ")}”.`, [heard], left, () => {
      forgetQuestionAnswer(target);
      openAgain(`work:${work.id}`);
    });
  }
}

/** A group's Send all, from its open card: the card goes now, and a note takes it back for as long
 * as it can be. The press is the window's (store/group-press.ts), so leaving the page changes
 * nothing, and what stops it says so itself. */
export function groupGoes(
  need: Extract<Need, { from: "approval" }>,
  { count, waitMs, undo }: GroupSend,
): void {
  const group = need.part.card.group ?? "";
  const id = toast(`Sending ${count}.`, {
    ms: waitMs,
    action: {
      label: "Undo",
      onClick: () => {
        undo();
        openAgain(need.key);
      },
    },
  });
  const stop = $groupPresses.listen((now) => {
    if (now[group]?.phase === "held") return;
    stop();
    dismissToast(id);
  });
}
