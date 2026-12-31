// A Compose press's phases (listening, working, an answer, questions), what the capsule says
// while one goes, and how a working press takes the engine's events for its session.
import {
  type ApprovalCard,
  type AskedQuestion,
  type ComposeSubmitResult,
  type ConnectCard,
  type MessageCompletePayload,
  type ModelKeyView,
  RPC_ERROR_CODES,
  type RunFailure,
  type SessionEvent,
} from "../../contract/generated";
import type { HandOver } from "./atlas-window";
import type { NoticeAct, PointedTarget, PressOutcome, SeenRow } from "../../preload/bridge";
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

/** How long the key pressed while Atlas works shows `busy` before the Status line comes back. */
export const STILL_MS = 2_600;

/** What the capsule says when a press can't go on; out of reach is said the window's way, whether
 * the press never got there or its connection dropped. */
export const NOTICES = {
  unreachable: OUT_OF_REACH,
  failed: "Atlas couldn't finish that.",
  busy: "Still on your last ask.",
  lost: OUT_OF_REACH,
};

/** Why a press's run failed, as the capsule says it, with the key that fixes it when there is one;
 * an engine that sends no reason fails as "other". */
export const FAILED: Record<RunFailure, { text: string; act?: NoticeAct }> = {
  model_off: { text: "Atlas's model is off.", act: OPEN_ATLAS },
  allowance_used: {
    text: "Your free week's AI allowance is used up.",
    act: OPEN_ATLAS,
  },
  your_key: {
    text: "Atlas needs your AI key. Add it in Settings › Language.",
    act: OPEN_MODEL,
  },
  model_busy: { text: "Atlas's model is busy. Try again in a moment." },
  too_slow: { text: "Atlas's model took too long. Try again." },
  other: { text: NOTICES.failed },
};

/** A press held on the user's own AI, in the words for what Settings › Language offers on this
 * Atlas (`heldOn`): with nothing chosen, its choices; on a subscription that can't run, the
 * engine's first sentence, which names it and what is wrong; else the key. Its key opens
 * Settings › Language. */
export function heldOnYourAi(
  on: HeldOn,
  said: string | null | undefined,
): { text: string; act?: NoticeAct } {
  if (on === "no-ai")
    return {
      text: `${NO_AI.title}. Choose a subscription or add a key in Settings › Language.`,
      act: OPEN_MODEL,
    };
  const first = said?.match(/^.*?\.(?=\s|$)/)?.[0];
  return on === "subscription" && first ? { text: first, act: OPEN_MODEL } : FAILED.your_key;
}

/** Says through `fail` why a press's run failed: at once, or, held on the user's own AI, once
 * Settings › Language's read says what that page offers (`heldOnYourAi`). */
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

/** The words heard, shown once on release, stay at least this long before a Status line replaces
 * them. */
export const HEARD_MS = 600;

export const thinking = (heard: string | null | undefined, pointed?: PointedTarget | null) => ({
  ...THINKING,
  ...(heard?.trim() && { heard: heard.trim() }),
  ...(pointed && { pointed }),
});

/** The press ended before its words did anything (Esc, or the capsule closed). */
export const STOPPED: PressOutcome = { went: "nothing", notice: null };

/** Timers running while a press works (busy notice, heard-words hold). */
interface WorkingTimers {
  /** The key was pressed while Atlas works: the bar says it is still on the last ask until this
   * timer brings the Status line back. */
  still?: Timer;
  heard?: Timer;
}

/** What Atlas heard: shown in the line's place until the first Status line, and at least until
 * `until` (epoch ms). */
interface WorkingHeard {
  text: string | null;
  until: number;
}

/** Whether this press targets a screen region picked with Point and Chat. */
type PointState = { kind: "none" } | { kind: "pointed"; target: PointedTarget };
export const NO_POINT: PointState = { kind: "none" };

/** Optional visual and status accessories shown on an answer sheet. */
interface AnswerSheet {
  /** What Atlas looked at for the press, or why not, as the row says it. */
  seen?: SeenRow;
  /** The Connect card the run put up, in its compact form. */
  connect?: { name: string; why: string };
  /** Atlas's own small visual, and whether the full answer is more than fits. */
  visual?: { content: AnswerVisual; bigger: boolean };
}

/** A Compose session may be reused. Keep the accepted message with its session across grants. */
type Turn = Pick<ComposeSubmitResult, "session_id" | "message_id">;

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
  turn: Turn | null;
  /** Events that came before the press's answer named its session. */
  early: SessionEvent[];
  stopRequested: boolean;
  questions: AskedQuestion[];
  /** The cards this run drafted, in order, each as the engine last said it stands. */
  drafted: ApprovalCard[];
  /** Stops hearing the engine for this run: its events, and its connection dropping. */
  stopHearing: () => void;
  context: Promise<Capture>;
  /** A new press can address a waiting card once the window accepted the previous ask. */
  window?: { kind: "routing" | "following"; hand: HandOver };
  timers: WorkingTimers;
  heard: WorkingHeard;
  /** The catalog's Connect card the run put up: the answer offers its key. */
  connect?: ConnectCard;
  /** The press followed up what the capsule showed. */
  follow: boolean;
  /** The capture proved a field to type into. */
  destination: "insert" | "replace" | "none";
  /** What the press looked at, once its capture is back; `{ state: "none" }` before or for Atlas's
   * window. */
  seen: Seen | { state: "none" };
  /** Answer tokens streamed so far during this run. */
  streamed: string;
  /** Whether any live tokens streamed during this run, so finish skips word-by-word reveal. */
  streamedAny: boolean;
  /** Cropped screen area picked with Point and Chat, carried through working and answer views. */
  point: PointState;
}

export interface Answer {
  kind: "answer";
  /** The session of the press it answers, which its typing belongs to. */
  turn: Turn | null;
  text: string;
  insertable: boolean;
  edit: { id: string; owner: string; replace: boolean } | undefined;
  app: string | null;
  /** Its clock: it closes when this runs out, stopped while the user reads. */
  timer: ReadingClock;
  line: string | null;
  card?: DraftedCard;
  context: Promise<Capture>;
  /** Tab's 30 s: when it runs out, Tab goes back to the apps and the foot's hint goes. */
  tabTimer?: Timer;
  /** A click back in the user's app settled it. */
  settled: boolean;
  /** It teaches how to ask more. */
  askMore: boolean;
  /** The engine can open the press's session at this answer: the sheet has the door. */
  openable: boolean;
  /** Final answer was already streamed live into the sheet. */
  instant: boolean;
  sheet: AnswerSheet;
  point: PointState;
}

export type PointAsk = {
  kind: "point-ask";
  app: string | null;
  line?: string | null;
  timer: ReadingClock;
  context: Promise<Capture>;
} & (
  | Pick<PointedTarget, "label" | "thumbnail" | "width" | "height">
  | { typeId: string; owner: string }
);

export function pointedOf(point: PointAsk): PointedTarget | undefined {
  if ("typeId" in point) return undefined;
  return {
    label: point.label,
    sizeLabel: `${Math.round(point.width)} × ${Math.round(point.height)}`,
    thumbnail: point.thumbnail,
    width: point.width,
    height: point.height,
  };
}

export type Phase =
  | { kind: "idle" }
  | { kind: "picking" }
  /** `inAtlas`: Atlas's own window was in front as the key went down. `over`: the answer whose
   * drafted card was waiting then, which the words act on first. `stood`: what showed as the key
   * went
   * down, its clock stopped; it comes back if the press ends with no words. */
  | {
      kind: "listening";
      under?: string;
      typing?: { id: string; owner: string };
      inAtlas: boolean;
      over?: Answer;
      /** The revision `over`'s card had as the key went down: a word acts on that. */
      saidTo?: number;
      stood?: Shown;
      /** Atlas's window took focus while this press listened over a waiting card: if the press ends
       * with no words the card does not come back. */
      cameForward?: true;
      context?: Promise<Capture>;
      /** Cropped screen region docked inside the listening pill. */
      pointed?: PointedTarget;
      /** Entered listening straight from Point selection (not manually over the typing box):
       * Escape cancels cleanly to idle instead of opening the typing box. */
      autoPointed?: true;
      /** Actionable mic/voice failure line intercepted while a picked region stands under this
       * press, shown in the fallback point-ask sheet so the user keeps their crop. */
      fallbackLine?: string;
    }
  | Working
  | Answer
  | PointAsk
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
/** What the capsule shows that a press can follow up: an answer, questions, or a picked target. */
export type Shown = Answer | Questions | PointAsk;

export function refused(error: unknown): string {
  const code = typeof error === "object" && error && "code" in error ? error.code : null;
  return code === RPC_ERROR_CODES.SESSION_BUSY ? NOTICES.busy : NOTICES.unreachable;
}

type EventOutcome = { kind: "complete"; payload: MessageCompletePayload } | { kind: "show" } | null;

/** Takes one of the working press's session events into it; returns the ending once the run
 * finished, `{ kind: "show" }` when live streaming changed what the capsule shows, else null. */
export function takeEvent(working: Working, event: SessionEvent): EventOutcome {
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
    case "approval.request": {
      const card = event.payload.card;
      if (
        card.session_id === working.turn?.session_id &&
        card.status === "pending" &&
        !working.drafted.some((draft) => draft.id === card.id)
      )
        working.drafted.push(card);
      break;
    }
    case "approval.update": {
      const changed = event.payload.card;
      if (changed.session_id !== working.turn?.session_id) break;
      working.drafted = working.drafted.map((card) =>
        card.id === changed.id && card.kind === changed.kind ? changed : card,
      );
      break;
    }
    case "message.delta":
      if (event.payload.text.length > 0) {
        working.streamed += event.payload.text;
        working.streamedAny = true;
        clearTimeout(working.timers.heard);
        return { kind: "show" };
      }
      break;
    case "message.retract":
      if (working.streamed.length > 0 || working.streamedAny) {
        working.streamed = "";
        working.streamedAny = false;
        return { kind: "show" };
      }
      break;
    case "message.complete":
      if (event.payload.status === "yielded") break;
      working.held.stop();
      working.stopHearing();
      return { kind: "complete", payload: event.payload };
    case "connect.card":
      if (event.payload.card.state === "waiting") working.connect = event.payload.card;
      break;
    // Chat-only events ignored in Compose: the Status line and streamed answer cover the press.
    case "computer.update":
    case "mcp_app.card":
    case "model_setup.card":
    case "coding_job.card":
    case "secure_form.card":
    case "saved_login.card":
    case "screen.requested":
    case "info_cards.shown":
    case "secret_request.card":
    case "onepassword.login_request":
    case "ai.changed":
    case "message.correction":
    case "message.posted":
    case "message.sent_delta":
    case "message.sent_retract":
    case "message.sent":
    case "message.reaction":
    case "reasoning.thought":
    case "session.title":
    case "status.update":
    case "tool.start":
    case "tool.complete":
    case "tool.waiting":
    case "tool.output_delta":
      break;
    default: {
      const _exhaustive: never = event;
      void _exhaustive;
    }
  }
  return null;
}

/** The capsule while the press works: live streamed tokens show in the answer sheet, otherwise
 * what Atlas heard holds the line's place until a Status line has shown. */
export function workingView(working: Working): CapsuleView {
  const { going, line, timers, point } = working;
  const pointed = point.kind === "pointed" ? point.target : undefined;
  if (working.streamed.length > 0 && !timers.still) {
    working.heard.text = null;
    return {
      kind: "answer",
      text: working.streamed,
      insertable: false,
      line: null,
      streaming: true,
      ...(pointed && { pointed }),
    };
  }
  const shown = timers.still ? NOTICES.busy : line;
  if (line !== null) working.heard.text = null;
  const heard = working.heard.text;
  return shown === null && heard
    ? { kind: "working", going, line: null, heard, ...(pointed && { pointed }) }
    : // The key pressed while Atlas works is told how to stop it at once.
      {
        kind: "working",
        going,
        line: shown,
        ...(timers.still && { escNow: true as const }),
        ...(pointed && { pointed }),
      };
}

export function answerView(answer: Answer): CapsuleView {
  const { text, insertable, line, card, app, settled, askMore, openable, instant, sheet, point } =
    answer;
  const pointed = point.kind === "pointed" ? point.target : undefined;
  const { seen, connect, visual } = sheet;
  const closesAt = answer.timer.closesAt;
  return {
    kind: "answer",
    text,
    insertable,
    ...(insertable && answer.edit && { insertId: answer.edit.id }),
    ...(insertable && answer.edit?.replace && { replace: true }),
    line,
    app,
    ...(settled && { settled: true as const }),
    ...(askMore && { askMore: true as const }),
    ...(seen && { seen }),
    ...(connect && { connect }),
    ...(visual && { visual: visual.content, ...(visual.bigger && { bigger: true as const }) }),
    ...(openable && { openable: true as const }),
    ...(instant && { instant: true as const }),
    ...(closesAt !== null && { closesAt }),
    ...(card && { card: card.view }),
    ...(pointed && { pointed }),
  };
}

export function questionsView(
  questions: Extract<Phase, { kind: "questions" }>,
  zone: string | null,
): CapsuleView {
  const closesAt = questions.timer.closesAt;
  return {
    kind: "questions",
    lead: questions.lead,
    questions: questions.questions,
    line: questions.line,
    ...(zone !== null && { zone }),
    ...(closesAt !== null && { closesAt }),
  };
}

export function pointAskView(point: PointAsk): CapsuleView {
  if ("typeId" in point)
    return { kind: "point-ask", typeId: point.typeId, ...(point.line && { line: point.line }) };
  return {
    kind: "point-ask",
    label: point.label,
    thumbnail: point.thumbnail,
    width: point.width,
    height: point.height,
    ...(point.line && { line: point.line }),
  };
}
