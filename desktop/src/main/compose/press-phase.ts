// A Compose press's phases (listening, working, an answer, questions), what the capsule says
// while one goes, and how a working press takes the engine's events for its session.
import {
  type ApprovalCard,
  type AskedQuestion,
  type ConnectCard,
  type MessageCompletePayload,
  type ModelKeyView,
  RPC_ERROR_CODES,
  type RunFailure,
  type SessionEvent,
} from "../../contract/generated";
import type { NoticeAct, PressOutcome, SeenRow } from "../../preload/bridge";
import { OPEN_ATLAS, OPEN_MODEL } from "./capsule-words";
import { type HeldOn, heldOn, NO_AI } from "../../shared/no-ai";
import type { Seen } from "./seen";
import type { AnswerVisual } from "../../shared/answer-visual";
import { OUT_OF_REACH } from "../../shared/reach";
import type { HeldLine } from "../../shared/status-line";
import type { CapsuleView } from "../listening";
import type { Capture } from "./context";
import type { DraftedCard } from "./drafted-card";
import type { ReadingClock } from "./reading-clock";

/** Whether the key pressed while Atlas works stops the run (the old way). Fable's ruling
 * (REDESIGN-PILL F8, FIX-SPEC-PILL P5): it never does; Esc is the only stop. A different ruling is
 * this one line. */
export const KEY_STOPS_WORK = false;

/** How long the key pressed while Atlas works shows `busy` before the Status line comes back. */
export const STILL_MS = 2_600;

/** What the capsule says when a press can't go on. Out of reach is said one way, the window's
 * (R191, P-R202), whether the press never got there or its connection dropped before it was sent. */
export const NOTICES = {
  unreachable: OUT_OF_REACH,
  failed: "Atlas couldn't finish that.",
  busy: "Still on your last ask.",
  lost: OUT_OF_REACH,
};

/** Why a press's run failed, as the capsule says it, with the key that fixes it when there is one
 * (V13). An engine that sends no reason fails as "other". */
export const FAILED: Record<RunFailure, { text: string; act?: NoticeAct }> = {
  model_off: { text: "Atlas's model is off.", act: OPEN_ATLAS },
  allowance_used: {
    text: "Your free week's AI allowance is used up.",
    act: OPEN_ATLAS,
  },
  your_key: {
    text: "Atlas needs your AI key. Add it in Settings › Model.",
    act: OPEN_MODEL,
  },
  model_busy: { text: "Atlas's model is busy. Try again in a moment." },
  too_slow: { text: "Atlas's model took too long. Try again." },
  other: { text: NOTICES.failed },
};

/** A press held on the user's own AI, in the words for what Settings › Model offers on this Atlas
 * (`heldOn`): with nothing chosen, its choices; on a subscription that can't run, the engine's
 * first sentence, which names it and what is wrong; else the key. Its key opens Settings › Model. */
export function heldOnYourAi(
  on: HeldOn,
  said: string | null | undefined,
): { text: string; act?: NoticeAct } {
  if (on === "no-ai")
    return {
      text: `${NO_AI.title}. Choose a subscription or add a key in Settings › Model.`,
      act: OPEN_MODEL,
    };
  const first = said?.match(/^.*?\.(?=\s|$)/)?.[0];
  return on === "subscription" && first ? { text: first, act: OPEN_MODEL } : FAILED.your_key;
}

/** Says through `fail` why a press's run failed: at once, or, held on the user's own AI, once
 * Settings › Model's read says what that page offers (`heldOnYourAi`). */
export function sayFailed(
  done: MessageCompletePayload,
  engine: { modelKey(): Promise<Pick<ModelKeyView, "use" | "plan">> },
  fail: (text: string, act?: NoticeAct) => void,
): void {
  if (done.reason !== "your_key") {
    const failed = FAILED[done.reason ?? "other"];
    return fail(failed.text, failed.act);
  }
  void engine
    .modelKey()
    .then(heldOn, () => "key" as const)
    .then((on) => {
      const failed = heldOnYourAi(on, done.error);
      fail(failed.text, failed.act);
    });
}

/** The words heard, before the press reaches Atlas: the orb thinks, with no line. */
export const THINKING = { kind: "working", going: false, line: null } as const;

/** Whether the capsule shows what it heard once, on release, until the first Status line
 * (Compose only). A different ruling is this one line. */
export const HEARD_LINE = true;
/** The heard line stays at least this long before a Status line replaces it. */
export const HEARD_MS = 600;

/** The thinking view, with what Atlas heard when there is something and the line is on. */
export const thinking = (heard: string | null | undefined) =>
  HEARD_LINE && heard?.trim() ? { ...THINKING, heard: heard.trim() } : THINKING;

/** The press ended before its words did anything (Esc, or the capsule closed). */
export const STOPPED: PressOutcome = { went: "nothing", notice: null };

export interface Working {
  kind: "working";
  /** The capsule's line: the engine's Status line as shown, or a note on the press itself. */
  line: string | null;
  /** The engine's Status line, each held as long as the chat holds it before the next shows. */
  held: HeldLine;
  /** The press reached Atlas: the orb works. */
  going: boolean;
  /** Where the user was when they pressed; Tab types there. */
  app: string | null;
  sessionId?: string;
  /** Events that came before the press's answer named its session. */
  early: SessionEvent[];
  stopRequested: boolean;
  questions?: AskedQuestion[];
  /** The cards this run drafted, in order, each as the engine last said it stands. */
  drafted: ApprovalCard[];
  /** Stops hearing the engine for this run: its events, and its connection dropping. */
  stopHearing: () => void;
  context: Promise<Capture>;
  /** While Atlas's window has the words: drops them there and ends the press. */
  dropWords?: () => void;
  /** The key was pressed while Atlas works: the bar says it is still on the last ask until this
   * timer brings the Status line back (P5). */
  still?: Timer;
  /** What Atlas heard (P10): shown in the line's place until the first Status line, and at least
   * until `heardUntil` (epoch ms). */
  heard: string | null;
  heardUntil: number;
  heardTimer?: Timer;
  /** The catalog's Connect card the run put up (P20): the answer offers its key. */
  connect?: ConnectCard;
  /** The press followed up what the capsule showed (P26). */
  follow?: boolean;
  /** The capture proved a field to type into (P21). */
  hasTarget?: boolean;
  /** What the press looked at, once its capture is back; null for none (Atlas's window). */
  seen?: Seen | null;
  /** The user sent the words from the capsule's review: they never wait for Send again. */
  reviewed?: true;
}

export interface Answer {
  kind: "answer";
  /** The session of the press it answers, which its typing belongs to. */
  sessionId: string | null;
  text: string;
  insertable: boolean;
  app: string | null;
  /** Its clock: it closes when this runs out, stopped while the user reads (P7). */
  timer: ReadingClock;
  line: string | null;
  card?: DraftedCard;
  context: Promise<Capture>;
  /** Tab's 30 s (P7): when it runs out, Tab goes back to the apps and the foot's hint goes. */
  tabTimer?: Timer;
  /** A click back in the user's app settled it (P22). */
  settled?: true;
  /** It teaches how to ask more (P22). */
  askMore?: true;
  /** What Atlas looked at for the press, or why not, as the row says it (P17, P18). */
  seen?: SeenRow;
  /** The Connect card the run put up, in its compact form (P20). */
  connect?: { name: string; why: string };
  /** Atlas's own small visual (P23), and whether the full answer is more than fits. */
  visual?: AnswerVisual;
  bigger?: true;
  /** The engine can open the press's session at this answer: the sheet has the door (P47). */
  openable?: true;
}

export type Phase =
  | { kind: "idle" }
  /** `inAtlas`: Atlas's own window was in front as the key went down. `over`: the answer whose
   * drafted card was waiting then, which the words act on first. `stood`: what showed as the key
   * went down, its clock stopped; it comes back if the press ends with no words (P-R201) and goes
   * once words arrive that are not for it. */
  | {
      kind: "listening";
      under?: string;
      inAtlas: boolean;
      over?: Answer;
      /** The revision `over`'s card had as the key went down: a word acts on that (P-R205). */
      saidTo?: number;
      stood?: Shown;
      /** Atlas's window took focus while this press listened over a waiting card: if the press
       * ends with no words the card does not come back (REVIEW-1-3 F2). */
      cameForward?: true;
      context?: Promise<Capture>;
    }
  | Working
  /** What the press heard, held in the capsule for the user's Send before it goes anywhere as
   * their words: `decide` sends it (true; the press goes on as `then`) or drops it (false). */
  | {
      kind: "review";
      words: string;
      then: Working;
      decide: (send: boolean) => void;
    }
  | Answer
  | {
      kind: "questions";
      app: string | null;
      timer: ReadingClock;
      context: Promise<Capture>;
      lead: string;
      questions: AskedQuestion[];
      line: string | null;
    };

export type Timer = ReturnType<typeof setTimeout>;

export type Questions = Extract<Phase, { kind: "questions" }>;
/** What the capsule shows that a press can follow up: an answer (a card in it) or questions. */
export type Shown = Answer | Questions;

export function refused(error: unknown): string {
  const code = typeof error === "object" && error && "code" in error ? error.code : null;
  return code === RPC_ERROR_CODES.SESSION_BUSY ? NOTICES.busy : NOTICES.unreachable;
}

/** Takes one of the working press's session events into it; the ending it brings, once the run
 * ended, for the press to finish with, else null. */
export function takeEvent(working: Working, event: SessionEvent): MessageCompletePayload | null {
  switch (event.type) {
    case "status_line.set":
      working.held.set(event.payload.text);
      break;
    case "status_line.cleared":
      working.held.set(null);
      break;
    case "questions.asked":
      working.questions = event.payload.questions;
      break;
    case "approval.request":
      if (event.payload.card.status === "pending") working.drafted.push(event.payload.card);
      break;
    case "approval.update": {
      const changed = event.payload.card;
      working.drafted = working.drafted.map((card) => (card.id === changed.id ? changed : card));
      break;
    }
    case "message.complete":
      if (event.payload.status === "yielded") break;
      working.held.stop();
      working.stopHearing();
      return event.payload;
    // The engine sends Compose no steps or streamed words (an older one may): the Status line
    // says what Atlas does, and the ending carries its answer.
    case "connect.card":
      if (event.payload.card.state === "waiting") working.connect = event.payload.card;
      break;
    case "computer.update":
    case "mcp_app.card":
    case "coding_job.card":
    case "secure_form.card":
    case "saved_login.card":
    case "screen.requested":
    case "info_cards.shown":
    case "secret_request.card":
    case "message.correction":
    case "message.delta":
    case "message.retract":
    case "message.posted":
    case "message.sent":
    case "message.reaction":
    case "reasoning.thought":
    case "session.title":
    case "status.update":
    case "tool.start":
    case "tool.complete":
    case "tool.waiting":
      break;
    default: {
      const _exhaustive: never = event;
      void _exhaustive;
    }
  }
  return null;
}

/** The capsule while the press works. Once a Status line has shown, what Atlas heard has had its
 * turn and never comes back; until then it holds the line's place (P10). */
export function workingView(working: Working): CapsuleView {
  const { going, line, still } = working;
  const shown = still ? NOTICES.busy : line;
  if (line !== null) working.heard = null;
  const heard = working.heard;
  return shown === null && heard
    ? { kind: "working", going, line: null, heard }
    : // The key pressed while Atlas works is told how to stop it at once (P37).
      {
        kind: "working",
        going,
        line: shown,
        ...(still && { escNow: true as const }),
      };
}

/** The capsule showing an answer, its card's view with it. */
export function answerView(answer: Answer): CapsuleView {
  const { text, insertable, line, card, app, settled, askMore, seen, connect, visual, bigger } =
    answer;
  const closesAt = answer.timer.closesAt;
  return {
    kind: "answer",
    text,
    insertable,
    line,
    app,
    ...(settled && { settled }),
    ...(askMore && { askMore }),
    ...(seen && { seen }),
    ...(connect && { connect }),
    ...(visual && { visual }),
    ...(bigger && { bigger }),
    ...(answer.openable && { openable: true }),
    ...(closesAt !== null && { closesAt }),
    ...(card && { card: card.view }),
  };
}

/** The capsule asking the run's questions. */
export function questionsView(questions: Extract<Phase, { kind: "questions" }>): CapsuleView {
  const closesAt = questions.timer.closesAt;
  return {
    kind: "questions",
    lead: questions.lead,
    questions: questions.questions,
    line: questions.line,
    ...(closesAt !== null && { closesAt }),
  };
}
