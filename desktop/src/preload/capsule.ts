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
  /** `closing`: a press ended, so the capsule plays its exit before main parks it; false: a press
   * spoiled before it began, so the bead only fades; "fast": Esc or a click away, a quick fade. */
  | { kind: "hidden"; closing?: boolean | "fast" }
  /** The done beat (FIX-SPEC-PILL P4): a check in the orb's place and, when given, four words at
   * most beside it; main hides it after a moment. */
  | { kind: "done"; words: string | null }
  /** `under`: the Compose answer this press follows up, faded above the listening capsule.
   * `bead`: the key is down and the press hasn't begun: the orb alone in its closed capsule. */
  /** `teach`: the first presses ever (P11), the gesture beside the wave: "Speak, then let go"
   * (hold) or "Speak, then tap again" (tap, or a held key's press that latched). */
  | ({ kind: "listening"; under?: string; bead?: true; teach?: "hold" | "tap" } & SheetRoom)
  /** One line in the bar, eight words at most; `act`, the one key that fixes it (P8). */
  | {
      kind: "notice";
      text: string;
      act?: NoticeAct;
      /** A notice that names the key (P11): `how`, its keycaps, then `text` ("Hold ⌥ Space and
       * speak"). */
      how?: "Hold" | "Tap";
      caps?: string[];
    }
  /** Compose's press going: `line` beside the working light, the Status line as shown
   * ("Digging around…") or a note on the press itself (Screen Recording off, reconnecting), null
   * for the light alone; never a list of steps. `going`: the press reached Atlas, so the orb
   * works rather than thinks. */
  | {
      kind: "working";
      going: boolean;
      line: string | null;
      /** What Atlas heard (P10, D2), shown once in the line's place while it has no Status line:
       * Compose only, never Dictate. */
      heard?: string;
      /** The `esc` keycap shows from the first frame, not after two seconds: the line answers a
       * press made while Atlas works ("Still on your last ask.", P37). */
      escNow?: true;
    }
  /** Compose's answer or a Dictate transcript kept after delivery failed. `insertable`: Tab types it in. `line`: one line under it, such as a card
   * waiting in Approvals. */
  | ({
      kind: "answer";
      text: string;
      insertable: boolean;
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
      /** The engine can open this answer's session in Atlas (engine ask 3): `Open in Atlas`. */
      openable?: boolean;
      /** A click back in the user's app settled it (P22): Esc and Tab are the app's again. */
      settled?: true;
      /** What Atlas looked at for the press, or why not (P17, P18). */
      seen?: SeenRow;
      /** The catalog's Connect card the run put up, compact (P20): its line and `Connect {name}`,
       * which opens Connectors. Nothing is connected from the capsule. */
      connect?: { name: string; why: string };
      /** Atlas's own small visual, first in the sheet (P23), held to its bounds by main. */
      visual?: AnswerVisual;
      /** The full answer is more than fits (P23): with `openable`, Open in Atlas. */
      bigger?: true;
      /** The foot says how to ask more ("Hold ⌥ Space to ask more"), the first three times (P22). */
      askMore?: true;
    } & SheetRoom)
  /** What a press heard, held for the user's Send before it goes anywhere as their words: Send
   * sends it, Esc drops it. */
  | ({ kind: "review"; words: string } & SheetRoom)
  /** Compose asked the user back: `lead` is Atlas's line before its questions; `line` as an
   * answer's. */
  | ({
      kind: "questions";
      lead: string;
      questions: CapsuleQuestion[];
      line: string | null;
      closesAt?: number;
    } & SheetRoom);

/** A notice's one key (FIX-SPEC-PILL P8): its words, and what pressing it does, which main
 * carries out (a System Settings page, Atlas's window, a card in Needs you) before the capsule
 * goes. */
export interface NoticeAct {
  label: string;
  does:
    | "mic-settings"
    | "sound-settings"
    | "typing-settings"
    | "open-atlas"
    | "open-card"
    | "model-settings";
  card?: string;
}

/** The room the display gives the sheet (main sends it with the view, FIX-SPEC-PILL P7, P15): its
 * widest (420 under a 1440-wide work area, else 480) and its tallest (the smaller of 560 and 60% of
 * the work area's height). */
export interface SheetRoom {
  sheetWidest?: number;
  sheetTallest?: number;
}

/** The answer's look row (P17, P18): what Atlas looked at, or why it did not, in main's words;
 * `act`, the one key that would make it look (`Allow`), only where allowing would. */
export interface SeenRow {
  mark: "eye" | "eye-off";
  words: string;
  /** What a screen reader hears for the row. */
  label: string;
  act?: "screen-settings" | "typing-settings";
}

/** A card a Compose press drafted, as the capsule's answer offers it. */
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
  /** Atlas has been out of reach for 2 s: its keys wait, as the window's main keys do, and nothing
   * is decided until Atlas is back (P-R202). */
  unreached?: true;
  /** Its book when it carries money (P7): the sheet's light is cobalt for Grow, oxblood for Save,
   * plum with none. */
  book?: "grow" | "save" | null;
  /** Its money in words ("$48,000"), at the summary's end in the book's ink. */
  figure?: string | null;
  /** This press drafted it (FIX-SPEC-PILL P6): the user asked for it. The card "what needs me?"
   * brings was not asked for, so a spoken yes or dismiss doesn't decide it; it needs a click. */
  asked: boolean;
  /** A spoken yes being confirmed (N6, engine ask 1): the engine's question, and its clock (epoch
   * ms when it ends, and how long it waits). Only "yes" sends; any other word, Esc or the clock
   * drops back to the waiting card. */
  confirm?: { question: string; endsAt: number; waitMs: number };
}

/** A yes, Not now or a no on the capsule's card; "Send it myself" is the main window's (it opens
 * the Screen there), Try again a stuck card's, which the capsule never shows, Always allow a held
 * action's, which changes what Atlas does from then on only by its own click in the main window,
 * as an expired chat card's Always allow next time does, and Save to Drafts an email card's key in
 * the main window. */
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

/** One question Compose asks back, with the answers the user can tap: the wire's own. */
export type CapsuleQuestion = AskedQuestion;

/** What the user's words, said with the Compose key over Atlas's own window, did there: the window's
 * answer to main, which the capsule says
 * (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md). `acted`: it ran, or waits out its
 * Undo; `refused`: nothing ran, and the notice says why; `which`: two or more say phrases fit, so
 * nothing ran; `sent`: the words went into the window, as a message or an ask; `asked`: the lit
 * card asks about a first spoken yes; `unhandled`: the
 * window leaves them to an ordinary press. */
export type HeardOutcome =
  /** `short`: the same in four words or fewer, for the capsule's done beat; `notice` is the
   * window's own status line. */
  | { kind: "acted"; notice: string; short: string }
  /** `card`: the lit card that needs a click, which the capsule's `Open` key shows (P8). */
  | { kind: "refused"; notice: string; card?: string }
  | { kind: "which"; phrases: string[] }
  | { kind: "sent"; to: "question" | "chat" | "page" | "new-chat" }
  /** The lit card asks about a first spoken yes before it goes (V7, FIX-SPEC-QUEUE Q-R7): the
   * question is on the card in the window, so the capsule says nothing. */
  | { kind: "asked" }
  /** The words would go into the window as the user's own (a chat, the page's ask, a new chat):
   * held there unsent, for the capsule to show until the user sends them back `confirmed`. */
  | { kind: "review" }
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
    }
  | { went: "press" }
  | { went: "card"; card: CapsuleCard }
  /** The words wait in the capsule for the user's Send (a said press ends here). */
  | { went: "review"; words: string }
  | { went: "nothing"; notice: string | null };

/** Words the user said with the Compose key over Atlas's window, as the window hears them.
 * `dropped()` turns true once the user stopped the press: the window then acts on nothing. */
export interface Hearing {
  words: string;
  dropped(): boolean;
  /** The user sent these words from the capsule's review: they go into the window as they are. */
  confirmed?: boolean;
}

/** Main → the main window's preload: the user's words for the window to act on. `takeBy` (ms since
 * the epoch): words that reach the window later are left alone, since main runs them as an
 * ordinary press by then. */
export interface WordsHeard {
  id: string;
  words: string;
  takeBy: number;
  /** The user sent them from the capsule's review (`Hearing.confirmed`). */
  confirmed?: true;
}

/** The sounds a press makes (old Atlas shared/cue-spec.ts): `start` once the mic is live,
 * `success` when the text landed or an answer came, `clipboard` when the text went there instead,
 * `cancel` when the press ended with nothing, `error` with a refusal, `recording-stopped` when a
 * meeting's recording stops. */
export type CueKind = "start" | "success" | "clipboard" | "cancel" | "error" | "recording-stopped";

/** Capsule renderer → main: what the user did in the big capsule. */
export type CapsuleAction =
  | { kind: "meeting-answer"; yes: boolean }
  | { kind: "meeting-stop" }
  /** Keep recording: the answer to "Still in the meeting?". */
  | { kind: "meeting-keep" }
  /** Open brief: the main window on the offered meeting's brief; the offer stays up. */
  | { kind: "meeting-brief" }
  | { kind: "close" }
  | { kind: "retry-dictation" }
  /** The user's yes (or Not now) to the card the answer drafted, clicked in the sheet. */
  | { kind: "decide"; card: string; decision: CapsuleDecision }
  /** Open in Approvals: the main window on Approvals, that card lit (a click-only card). */
  | { kind: "open-approvals"; card: string }
  /** `text`: the part of the answer the user selected; the whole answer when left out. */
  | { kind: "copy"; text?: string }
  /** The user's answers to the questions, one per question, in order. */
  | { kind: "answers"; answers: string[] }
  /** How tall the capsule's content is now, in CSS pixels; `solid`: the sheet's and the bar's boxes
   * in the window's own pixels, what a click outside is measured against (P-R206). */
  | { kind: "height"; height: number; solid?: SolidBox[] }
  /** The pointer crossed onto the window's empty glass (true) or onto the sheet or the bar
   * (false): main passes the mouse through the glass only (P-R206). */
  | { kind: "glass"; over: boolean }
  /** The renderer listens for views, mic commands and cues now. */
  | { kind: "ready" }
  /** The notice's one key was pressed (P8). */
  | { kind: "notice-act" }
  /** Open in Atlas on a long answer, once the engine can open its session (engine ask 3). */
  | { kind: "open-in-atlas" }
  /** The user is reading the sheet (the pointer in it, or text selected), or stopped (P7). */
  | { kind: "reading"; held: boolean }
  /** The frame after the bead's view arrived (a verify run's key-to-paint timing). */
  | { kind: "painted"; view: "bead" | "answer" }
  /** The look row's `Allow` (P18): main opens that page of System Settings, and the capsule goes. */
  | { kind: "seen-act" }
  /** The Connect card's key (P20): main opens Atlas's window on Connectors, and the capsule goes. */
  | { kind: "connect" }
  /** Send on what a press heard, held for review: it goes. */
  | { kind: "send" }
  /** A mouse button went down on the sheet or the bar, and then up again (anywhere): macOS makes
   * Atlas the active app at that mouse-up, and main gives the front back (main/capsule-front.ts). */
  | { kind: "pointer-down" }
  | { kind: "pointer-up" };

/** A box the capsule draws (the sheet, the bar), in its window's own pixels (P-R206). */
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
  /** The last answer's: from its view sent to the first frame it was whole on the sheet (P25). */
  answer?: { paintedAfterSentMs: number | null } | null;
}

/** Main → capsule renderer: drive the mic for one take. */
export type MicCommand =
  | { kind: "open"; takeId: string }
  | { kind: "close"; takeId: string }
  | { kind: "drop"; takeId: string };

/** Capsule renderer → main: the mic's audio (50 ms PCM16 chunks) and its state. `live`: the
 * stream is open and its audio flowing. A closed event confirms draining only when drained is true. */
export type MicEvent =
  | { takeId: string; kind: "live" }
  | { takeId: string; kind: "audio"; pcm: ArrayBuffer }
  | { takeId: string; kind: "closed"; drained: boolean }
  | { takeId: string; kind: "failed"; reason: string };
