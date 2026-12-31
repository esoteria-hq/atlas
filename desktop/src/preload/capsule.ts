// The capsule's half of window.atlas: what main shows in the capsule window, what the user does
// there, its mic and its sounds, and what a press's words did.
import type { AnswerVisual } from "../shared/answer-visual";
import type { ApprovalDecision, AskedQuestion } from "../contract/generated";

/** An offered meeting's invite: its times (ISO), the app its link opens (Google Meet, Zoom),
 * who else is on it by name (the user left out) and whether its brief is ready to open. */
export interface OfferedMeeting {
  start: string;
  end: string;
  app: string | null;
  people: string[];
  briefReady: boolean;
}

/** The cropped screen area picked with Point and Chat, carried inside the capsule pill while
 * listening/working and shown as a context chip on the answer sheet. */
export interface PointedTarget {
  label: string;
  sizeLabel: string;
  thumbnail: string;
  width: number;
  height: number;
}

/** What the capsule shows. A notice hides itself after a few seconds; Compose's working, answer
 * and questions views are the big capsule, which takes clicks. */
export type CapsuleView =
  /** Asks to record a call: `scheduled`, one about to start that Join & record opens. Main settles
   * it unanswered at `closesAt` (epoch ms), `waitMs` after it showed; `meeting`, the invite's
   * facts when the calendar has one. */
  | {
      kind: "meeting-offer";
      title: string;
      scheduled: boolean;
      closesAt: number;
      waitMs: number;
      meeting: OfferedMeeting | null;
    }
  /** "Still in the meeting?", every two hours of a recording, asked in the capsule itself: Keep
   * recording or Stop recording. No answer by `stopsAt` (epoch ms, `waitMs` after it showed)
   * stops the take; `startedAt` is when the take began, for its clock. */
  | {
      kind: "meeting-check-in";
      title: string;
      startedAt: number;
      stopsAt: number;
      waitMs: number;
    }
  /** Active foreground full-screen control resting Stop pill: shown while an approved lease is
   * live so the user can abort at once with Stop or the global abort chord. */
  | {
      kind: "screen-control";
      shortcut: string;
      suspended?: boolean;
    }
  /** `closing`: a press ended, so the capsule plays its exit before main parks it; false: a press
   * spoiled before it began, so the bead only fades; "fast": Esc or a click away, a quick fade. */
  | { kind: "hidden"; closing?: boolean | "fast" }
  /** The done beat: a check in the orb's place and, when given, four words at most beside it; main
   * hides it after a moment. */
  | { kind: "done"; words: string | null }
  /**
   * `under`: the Compose answer this press follows up, faded above. `bead`: the key is down and the
   * press hasn't begun. `teach`: the first presses ever, the gesture beside the wave. `canPoint`:
   * shows the Point button on the capsule so the user can target a specific screen area. `pointed`:
   * the cropped region docked inside the capsule pill while listening hands-free. */
  | ({
      kind: "listening";
      mode?: "dictate" | "ask";
      app?: string;
      under?: string;
      bead?: true;
      teach?: "hold" | "tap";
      canPoint?: true;
      typeId?: string;
      pointed?: PointedTarget;
    } & SheetRoom)
  /** A writing decision, the result of the edit, or words kept for the user to copy. */
  | ({
      kind: "writing";
      id: string;
      app: string;
      stage: "review" | "undo" | "held" | "uncertain" | "restored" | "working";
      text: string;
      original?: string;
      replace?: boolean;
      notice?: string;
    } & SheetRoom)
  | ({ kind: "point-ask"; typeId: string; line?: string | null } & SheetRoom)
  /** Point and Chat fallback prompt sheet: shown when voice is unavailable or catches no words,
   * with the cropped screen target still pinned so the user can type or speak again. */
  | ({
      kind: "point-ask";
      label: string;
      thumbnail: string;
      width: number;
      height: number;
      line?: string | null;
    } & SheetRoom)
  /** One line in the bar, eight words at most; `act`, the one key that fixes it. */
  | {
      kind: "notice";
      text: string;
      act?: NoticeAct;
      /**
       * A notice that names the key: `how`, its keycaps, then `text` ("Hold ⌥ Space and speak").
       */
      how?: "Hold" | "Tap";
      caps?: string[];
    }
  /** Compose's press going: `line` beside the working light, the Status line as shown
   * ("Digging around…") or a note on the press itself (Screen Recording off, reconnecting), null
   * for the light alone; never a list of steps. `going`: the press reached Atlas, so the orb
   * works rather than thinks. */
  | {
      kind: "working";
      mode?: "dictate" | "ask";
      app?: string;
      going: boolean;
      line: string | null;
      /**
       * What Atlas heard, shown once in the line's place while it has no Status line: Compose only.
       */
      heard?: string;
      /**
       * The `esc` keycap shows from the first frame: the line answers a press made while Atlas
       * works.
       */
      escNow?: true;
      /** Cropped region picked with Point and Chat, shown compactly while Atlas works. */
      pointed?: PointedTarget;
    }
  /** Compose's answer or a Dictate transcript kept after delivery failed. `insertable`: Tab types it in. `line`: one line under it, such as a card
   * waiting in Approvals. */
  | ({
      kind: "answer";
      text: string;
      insertable: boolean;
      /** A delivery bound to this exact answer and its captured selection. */
      insertId?: string;
      replace?: boolean;
      line: string | null;
      /** The first card this press drafted, when it drafted any: the sheet offers its yes right
       * there, so a card is approved from the capsule. */
      card?: CapsuleCard | null;
      /** Dictate failure recovery only: retry transcription of the retained audio. */
      retry?: "ready" | "working";
      /** The app Tab types it into, named on the foot ("puts it in Mail"); null when unknown. */
      app?: string | null;
      /** In its clock's last seconds: when the capsule closes (epoch ms); the sheet draws it. */
      closesAt?: number;
      /** The engine can open this answer's session in Atlas: `Open in Atlas`. */
      openable?: boolean;
      /** A click back in the user's app settled it: Esc and Tab are the app's again. */
      settled?: true;
      /** What Atlas looked at for the press, or why not. */
      seen?: SeenRow;
      /**
       * The catalog's Connect card the run put up, compact: its line and `Connect {name}`, which
       * opens
       * Connectors; nothing is connected from the capsule. */
      connect?: { name: string; why: string };
      /** Atlas's own small visual, first in the sheet, held to its bounds by main. */
      visual?: AnswerVisual;
      /** The full answer is more than fits: with `openable`, Open in Atlas. */
      bigger?: true;
      /** The foot says how to ask more ("Hold ⌥ Space to ask more"), the first three times. */
      askMore?: true;
      /** Live tokens are still arriving from the model. */
      streaming?: true;
      /** Final answer was already streamed live into the sheet: show whole without re-revealing. */
      instant?: true;
      /** Cropped region picked with Point and Chat, shown as a context chip above the answer. */
      pointed?: PointedTarget;
    } & SheetRoom)
  /** Compose asked the user back: `lead` is Atlas's line before its questions; `line` as an
   * answer's. */
  | ({
      kind: "questions";
      lead: string;
      questions: CapsuleQuestion[];
      line: string | null;
      /** The user's own time zone, which the times on a question are drawn in. */
      zone?: string;
      closesAt?: number;
    } & SheetRoom);

/** A notice's one key: its words, and what pressing it does, which main carries out (a System
 * Settings page, Atlas's window, a card in Needs you) before the capsule goes. */
export interface NoticeAct {
  label: string;
  does:
    | "mic-settings"
    | "sound-settings"
    | "typing-settings"
    | "open-atlas"
    | "open-card"
    | "model-settings"
    | "speech-settings";
  card?: string;
}

/** The room the display gives the sheet (`sheetRoom` in shared/capsule-place.ts). */
export interface SheetRoom {
  sheetWidest?: number;
  sheetTallest?: number;
}

/** The answer's look row: what Atlas looked at, or why not; `act`, the one key that would make it
 * look (`Allow`), only where allowing would. */
export interface SeenRow {
  mark: "eye" | "eye-off";
  words: string;
  /** What a screen reader hears for the row. */
  label: string;
  act?: "screen-settings" | "typing-settings";
}

export interface CapsuleCard {
  id: string;
  /** The card's one line, such as "Email to priya@acme.com: Contract". */
  summary: string;
  /** Only a click in the main window approves it: the sheet offers Open in Approvals, never
   * Approve (docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md). */
  clickOnly: boolean;
  /** What its yes does, as the engine names it on the card ("Book", "Send"): its key's word, said
   * in the hint. */
  yes: string;
  /** The words on its yes key where they say more than `yes`: a send names who it reaches ("Send
   * to Sam"). Never what is said; absent, the key says `yes`. */
  yesKey?: string;
  /** What became of the user's decision, in words ("Sending…", "Dismissed."); null before one. */
  outcome: string | null;
  /** The user can decide it here now: its keys show. */
  waiting: boolean;
  /** Atlas has been out of reach for 2 s: its keys wait, as the window's main keys do. */
  unreached?: true;
  /** Its book when it carries money: the sheet's light is cobalt for Grow, oxblood for Save, plum
   * with none. */
  book?: "grow" | "save" | null;
  /** Its money in words ("$48,000"), at the summary's end in the book's ink. */
  figure?: string | null;
  /** This press drafted it, so the user asked for it; a card not asked for needs a click, not a
   * spoken yes or dismiss. */
  asked: boolean;
  /** A spoken yes being confirmed: the engine's question and its clock (epoch ms when it ends, and
   * how long it waits). Only "yes" sends; any other word, Esc or the clock drops back. */
  confirm?: { question: string; endsAt: number; waitMs: number };
}

/**
 * A yes, Not now or a no on the capsule's card; every other decision is the main window's alone.
 */
export type CapsuleDecision = Exclude<
  ApprovalDecision,
  | "do_it_myself"
  | "try_again"
  | "back_now"
  | "always_allow"
  | "save_draft"
  | "always_allow_next_time"
  | "never"
>;

export type CapsuleQuestion = AskedQuestion;

/** What the user's words, said with the Compose key over Atlas's own window, did there
 * (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md): `which`, two or more say phrases
 * fit so nothing ran; `sent`, the words went into the window; `unhandled`, left to an ordinary
 * press. */
export type HeardOutcome =
  /** `short`: the same in four words or fewer, for the capsule's done beat; `notice` is the
   * window's own status line. */
  | { kind: "acted"; notice: string; short: string }
  /** `card`: the lit card that needs a click, which the capsule's `Open` key shows. */
  | { kind: "refused"; notice: string; card?: string }
  | { kind: "which"; phrases: string[] }
  | { kind: "sent"; to: "question" | "chat" | "page" | "new-chat" }
  /** The lit card asks about a first spoken yes before it goes; the question is on the card in the
   * window, so the capsule says nothing. */
  | { kind: "asked" }
  | { kind: "unhandled" };

/** What a press's words did, as verify-atlas's `say` reads it (main/verify-run.ts): `window`, Atlas's
 * window answered `outcome` and the capsule said `notice` (null: it closed quietly); `press`, they
 * ran as an ordinary press, about Atlas's window or following up what the capsule showed; `card`,
 * they went to the card the capsule shows, which now reads `card`; `nothing`, nothing ran and the
 * capsule said `notice` (null: it closed). */
export type PressOutcome =
  | {
      went: "window";
      outcome: Exclude<HeardOutcome, { kind: "unhandled" }>;
      notice: string | null;
      following?: true;
    }
  | { went: "press" }
  | { went: "card"; card: CapsuleCard }
  | { went: "nothing"; notice: string | null };

/** Words the user said with the Compose key over Atlas's window, as the window hears them.
 * `dropped()` turns true once the user stopped the press: the window then acts on nothing. */
export interface Hearing {
  /** Desktop only. Observe the same answer the window is already getting. */
  follow?(answer: Promise<WindowReply>, release?: (stop: boolean) => void): void;
  words: string;
  dropped(): boolean;
}

/** A single visible reply, with no tool output, reasoning, card data or insertion target. */
export type WindowReply =
  | { kind: "answer"; text: string }
  | { kind: "failed" }
  | { kind: "interrupted" }
  | { kind: "done" };

export type WindowOutcome =
  | HeardOutcome
  | { kind: "following"; sent: Extract<HeardOutcome, { kind: "sent" | "acted" }> }
  | { kind: "reply"; reply: WindowReply };

/** Main → the main window's preload: the user's words for the window to act on. `takeBy` (ms since
 * the epoch): words that reach the window later are left alone, since main runs them as an
 * ordinary press by then. */
export interface WordsHeard {
  id: string;
  words: string;
  takeBy: number;
}

/** The sounds a press makes: `start` once the mic is live, `success` when the text landed or an
 * answer came, `clipboard` when it went there instead, `cancel` with nothing, `error` with a
 * refusal, `recording-stopped` when a meeting's recording stops. */
export type CueKind = "start" | "success" | "clipboard" | "cancel" | "error" | "recording-stopped";

const WRITING_CHOICES = ["accept", "original", "undo", "copy", "close"] as const;
type WritingAction = { kind: "writing"; id: string; act: (typeof WRITING_CHOICES)[number] };

/** The renderer may choose from the current take. Only main knows its text and target. */
export function isWritingAction(value: unknown): value is WritingAction {
  return (
    typeof value === "object" &&
    value !== null &&
    "kind" in value &&
    value.kind === "writing" &&
    "id" in value &&
    typeof value.id === "string" &&
    value.id.trim().length > 0 &&
    "act" in value &&
    WRITING_CHOICES.some((choice) => value.act === choice) &&
    Object.keys(value).length === 3
  );
}

/** Capsule renderer → main: what the user did in the big capsule. */
export type CapsuleAction =
  | WritingAction
  | { kind: "meeting-answer"; yes: boolean }
  | { kind: "meeting-stop" }
  /** Keep recording: the answer to "Still in the meeting?". */
  | { kind: "meeting-keep" }
  /** Open brief: the main window on the offered meeting's brief; the offer stays up. */
  | { kind: "meeting-brief" }
  /** Stop button clicked on the foreground screen-control resting pill. */
  | { kind: "screen-control-stop" }
  | { kind: "close" }
  | { kind: "retry-dictation" }
  /** The user's yes (or Not now) to the card the answer drafted, clicked in the sheet. */
  | { kind: "decide"; card: string; decision: CapsuleDecision }
  /** Open in Approvals: the main window on Approvals, that card lit (a click-only card). */
  | { kind: "open-approvals"; card: string }
  /** `text`: the part of the answer the user selected; the whole answer when left out. */
  | { kind: "copy"; text?: string }
  /** Insert button clicked on an insertable answer: types or pastes it into the user's app. */
  | { kind: "insert"; id?: string }
  /** The user's answers to the questions, one per question, in order. */
  | { kind: "answers"; answers: string[] }
  /** How tall the capsule's content is now, in CSS pixels; `solid`: the sheet's and the bar's boxes
   * in the window's own pixels, what a click outside is measured against. */
  | { kind: "height"; height: number; solid?: SolidBox[] }
  /** The pointer crossed onto the window's empty glass (true) or onto the sheet or the bar (false):
   * main passes the mouse through the glass only. */
  | { kind: "glass"; over: boolean }
  /** The renderer listens for views, mic commands and cues now. */
  | { kind: "ready" }
  /** The notice's one key was pressed. */
  | { kind: "notice-act" }
  /** Open in Atlas on a long answer. */
  | { kind: "open-in-atlas" }
  /** The user is reading the sheet (the pointer in it, or text selected), or stopped. */
  | { kind: "reading"; held: boolean }
  /** The frame after the bead's view arrived (a verify run's key-to-paint timing). */
  | { kind: "painted"; view: "bead" | "answer" }
  /** The look row's `Allow`: main opens that page of System Settings, and the capsule goes. */
  | { kind: "seen-act" }
  /** The Connect card's key: main opens Atlas's window on Connectors, and the capsule goes. */
  | { kind: "connect" }
  /** Point button clicked on the listening capsule: enters screen-picking mode. */
  | { kind: "point-start" }
  /** User submitted a typed prompt for the picked screen target. */
  | { kind: "point-submit"; text: string; id?: string }
  | { kind: "type-start"; id: string }
  | { kind: "type-cancel"; id: string }
  /** User asked to pick a different screen region from the point-ask sheet. */
  | { kind: "point-repick" }
  /** A mouse button went down on the sheet or the bar, and then up again (anywhere): macOS makes
   * Atlas the active app at that mouse-up, and main gives the front back (main/capsule-front.ts). */
  | { kind: "pointer-down" }
  | { kind: "pointer-up" };

/** A box the capsule draws (the sheet, the bar), in its window's own pixels. */
export interface SolidBox {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** The capsule window as a verify run reads it (main/capsule.ts inspect): where it is, how opaque,
 * what it shows, and the work area of its display. */
export interface CapsuleState {
  bounds: { x: number; y: number; width: number; height: number };
  opacity: number;
  view: CapsuleView["kind"];
  display: { x: number; y: number; width: number; height: number };
  /** On a verify run, the last bead's timings in main's clock (ms): its view sent after the press
   * began, and its first frame reported after the send; null before a bead. `fromKey`: the press
   * began when the key went down, as the helper stamped it; false, when main heard it (a verify
   * run's own bead, or a helper that didn't say). */
  press: {
    sentAfterPressMs: number;
    paintedAfterSentMs: number | null;
    fromKey: boolean;
  } | null;
  /** The last answer's: from its view sent to the first frame it was whole on the sheet. */
  answer?: { paintedAfterSentMs: number | null } | null;
}

/** Main → capsule renderer: drive the mic for one take. */
export type MicCommand =
  | { kind: "open"; takeId: string }
  | { kind: "close"; takeId: string }
  | { kind: "drop"; takeId: string };

/** Capsule renderer → main: the mic's audio (50 ms PCM16 chunks) and its state. `live`: the
 * stream is open and its audio flowing; `echoCancelling`, whether the browser turned it on
 * (without it the start tone comes back whole). A closed event confirms draining only when drained
 * is true. */
export type MicEvent =
  | { takeId: string; kind: "live"; echoCancelling?: boolean }
  | { takeId: string; kind: "audio"; pcm: ArrayBuffer }
  | { takeId: string; kind: "closed"; drained: boolean }
  | { takeId: string; kind: "failed"; reason: string };
