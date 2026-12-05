// Chat in the orb: the open session's transcript, whether a run is going, sending a message (a
// correction while Atlas works), editing one, regenerating the last reply or stopping one, and
// opening a stored session or starting a fresh one, deciding Atlas's approval cards and rating its
// replies, and each chat's turn state (`turns.ts`). A long session compressed mid-run keeps every
// message; the ones compression compacted can't be edited. Split by topic: the transcript's shape
// and changes (`chat-transcript.ts`), run events (`chat-run-events.ts`), stored history
// (`chat-history.ts`), the open session (`chat-session.ts`), sending (`chat-send.ts`), cards
// (`chat-cards.ts`) and ratings (`chat-rating.ts`).
import { onMount, type ReadableAtom } from "nanostores";
import type {
  ApprovalCard,
  ApprovalDecision,
  DecisionBy,
  RunStatus,
} from "../../contract/generated";
import type { EngineClient } from "../api";
import type { ChatCopies } from "../api/chat-pages";
import { type CardEdits, cardDecisions } from "./chat-cards";
import type { SpokenDecide } from "../../shared/spoken-rule";
import type { DraftSubmission } from "./card-drafts";
import type { SentFiles } from "./chat-files";
import { type RateRequest, replyRatings } from "./chat-rating";
import { runEventListener } from "./chat-run-events";
import { createSending, type SentWith } from "./chat-send";
import { createOpenSession } from "./chat-session";
import { type ChatState, createTranscript, type StartedFrom } from "./chat-transcript";
import { type ChatTurn, createTurns } from "./turns";

export type {
  Comeback,
  CardPart,
  ChatState,
  Correction,
  RepMessage,
  Reply,
  ReplyPart,
  ReplyText,
  SentMessage,
  StartedFrom,
  ToolStep,
  TranscriptMessage,
} from "./chat-transcript";
export type { CardEdits } from "./chat-cards";
export type { MessageFile, SentFiles } from "./chat-files";
export type { SentWith } from "./chat-send";

export interface Chat {
  readonly $chat: ReadableAtom<ChatState>;
  /** Each chat's turn as the engine says it, by session id (`turns.ts`: `turnOf` reads one). */
  readonly $turns: ReadableAtom<ReadonlyMap<string, ChatTurn>>;
  /**
   * Send the rep's message, opening the session first if there is none. While a run is going it
   * is a correction: it shows inside the reply at once, and the run takes it in. Returns false
   * and does nothing when it can't go now (empty, not connected, or a session still opening).
   * What goes with it (files, what the window showed, a Canvas's picked part): `SentWith`.
   */
  send(text: string, sentWith?: SentWith): boolean;
  /**
   * Send files ahead of the rep's next message, opening the session first if there is none.
   * Answers the session they went to, which only their message may go to. Rejects with the
   * engine's refusal of any of them.
   */
  sendFiles(files: readonly File[]): Promise<SentFiles>;
  /**
   * Send `text` in place of the rep's message `id`: it and everything after it leave the
   * conversation, and Atlas answers the new text. Returns false and does nothing when it can't go
   * now (as for send, or the engine doesn't have that message yet).
   */
  edit(id: string, text: string): boolean;
  /** Ask the rep's last message again, in place of the reply after it; false when it can't go now. */
  regenerate(): boolean;
  /**
   * Stop the open chat's turn: its run (the reply keeps what Atlas wrote and ends marked
   * interrupted when the engine says so) or its job between runs. The turn shows stopping while
   * the Stop is on its way. False and nothing sent with no session open or no connection;
   * otherwise whether the engine took the stop. A stop that doesn't get through (false) gives the
   * turn back as it stands.
   */
  stop(): false | Promise<boolean>;
  /** Show a stored session's newest messages and attach to it, so sending continues it. The
   * session already open stays as it is, unless Atlas is out of reach: then, like any chat
   * opened then, it says it may be out of date and reads again once the connection is back. */
  open(sessionId: string): void;
  /** Reload only if this is still the current chat, after an externally answered question. */
  reload(sessionId: string): void;
  /** Leave the open session for a fresh one; the engine hears of it with its first message, and
   * of the area page it was started `from`, if any. */
  startNew(from?: StartedFrom | null): void;
  /** Load the open session's messages before those shown (`ChatState.older`). */
  showOlder(): Promise<void>;
  /** Read the open chat's earlier pages for its waiting cards (by key) not among what it shows,
   * a page at a time, as far as a card is looked for (`chat-session.ts`). */
  readEarlierFor(cards: readonly string[]): Promise<void>;
  /** The rep's thumbs on a reply: shown at once, and taken back if the engine refuses them. */
  rate(request: RateRequest): Promise<void>;
  /** The rep's Approve (with any edits) or Dismiss on an approval card in the transcript,
   * pressed or spoken: the card as the engine answered, null when it refused. */
  decide(
    cardId: string,
    decision: ApprovalDecision,
    by: DecisionBy,
    edits?: CardEdits,
    expectedRevision?: number,
    decisionId?: string,
    draft?: DraftSubmission,
    allowRecipients?: boolean,
    spoken?: SpokenDecide,
  ): Promise<ApprovalCard | null>;
}

export interface ChatOptions {
  /** The rep's message was accepted or a reply ended: which session is newest may have changed. */
  onActivity?: (ended?: RunStatus) => void;
  /** Each chat's kept newest page: a chat opens with it at once, and each load writes it. */
  copies?: ChatCopies;
  /** A message sent while Atlas worked that it will never read: its words, for the box. */
  onUnread?: (sessionId: string, text: string) => void;
}

/** The chat store over one engine connection. It listens to the engine only while observed. */
export function createChat(
  engine: EngineClient,
  { onActivity, copies, onUnread }: ChatOptions = {},
): Chat {
  const transcript = createTranscript(engine.state);
  const turns = createTurns((heard) =>
    engine.onProfileEvent("turn.state", ({ payload }) => heard(payload)),
  );
  // Each needs the other: the open session hands its events to the run-event listener, which
  // asks it whether the run's reply is on screen.
  const session = createOpenSession(engine, transcript, (event) => onRunEvent(event), copies);
  const onRunEvent = runEventListener(transcript, session, onActivity);
  const { send, sendFiles, edit, regenerate, stop } = createSending({
    engine,
    transcript,
    session,
    turns,
    onActivity,
    onUnread,
  });
  onMount(transcript.$chat, () => {
    const stopSession = session.listen();
    const stopTurns = turns.listen();
    return () => {
      stopSession();
      stopTurns();
    };
  });
  return {
    $chat: transcript.$chat,
    $turns: turns.$turns,
    send,
    sendFiles,
    edit,
    regenerate,
    stop,
    open: session.open,
    reload: session.reload,
    startNew: session.startNew,
    showOlder: session.showOlder,
    readEarlierFor: session.readEarlierFor,
    decide: cardDecisions(engine, transcript),
    rate: replyRatings(engine, transcript),
  };
}
