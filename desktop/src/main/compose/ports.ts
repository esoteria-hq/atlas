// The engine, native helper and window ports used by one Compose press.
import type { CapsuleSpoken } from "../../shared/spoken-rule";
import type {
  ApprovalCard,
  ApprovalDecision,
  ApprovalValueParams,
  ComposeAppActResult,
  ComposeScreen,
  ComposeSubmitResult,
  ComposeWindow,
  DecisionBy,
  ModelKeyView,
  SessionEvent,
} from "../../contract/generated";
import type { NeedsSummary } from "../../shared/needs-summary";
import type { Beat } from "../beats";
import type { Writing } from "../dictate/writing";
import type { PasteKey } from "../dictate/deliver";
import type { ClipboardPort, DictateHelper } from "../dictate/take";
import type { CapsulePort, EscapePort, OpenVoice, Refusal, Teaching } from "../listening";
import type { AtlasWindowPort } from "./atlas-window";
import type { Bounds } from "./capture-ring";
import type { Capture } from "./context";

export interface ComposeHelper extends DictateHelper {
  captureScreen(expectedApp?: string | null): Promise<Capture>;
  captureSelection(target: string): Promise<string | undefined>;
}

export interface ComposeEngine {
  /** Only events newer than this session cursor belong to the new press. */
  submit(
    instruction: string,
    screen: ComposeScreen,
    atPress?: boolean,
    frontWindow?: ComposeWindow,
  ): Promise<Pick<ComposeSubmitResult, "session_id" | "message_id" | "latest_seq">>;
  /** What the words ask of the card the capsule shows (`compose.app_act`), whose yes word is
   * `yesWord`. */
  appAct(words: string, yesWord?: string): Promise<ComposeAppActResult>;
  /** A grant can outlive its turn. With a message id stop only the task that asked. */
  interrupt(sessionId: string, messageId?: number): void;
  /** What Settings › Language says Atlas runs on (`model_key.get`): a press held on the user's own
   * AI names what that page offers. */
  modelKey(): Promise<Pick<ModelKeyView, "use" | "plan">>;
  /** The user's own time zone, read as a question with times on it comes; null until it is. */
  zone?(): string | null;
  /** Every session event the engine sends; returns the unsubscribe. On a gap, clear stale drafts
   * and identify the press to recover. */
  onEvent(
    listener: (event: SessionEvent) => void,
    stale?: (sessionId: string) => number | undefined,
  ): () => void;
  /** The user's decision on a card the capsule shows: approval.decide, clicked or said. */
  decide(
    card: string,
    decision: ApprovalDecision,
    by: DecisionBy,
    expectedRevision?: number,
    /** The spoken decide's fields (`lit`, `confirm_id`), only for an engine with the rule. */
    spoken?: CapsuleSpoken,
  ): Promise<ApprovalCard>;
  /** A change said to the card the capsule shows (approval.revise): the card rewritten, still
   * waiting. */
  revise(card: string, words: string, expectedRevision?: number): Promise<ApprovalCard>;
  /** The user's own figure for the card the capsule shows (approval.value). */
  value(card: string, figure: Omit<ApprovalValueParams, "approval_id">): Promise<ApprovalCard>;
  /** A card still waiting, read to put it in the capsule for "what needs me?"; null once it
   * doesn't wait. */
  card?(id: string): Promise<ApprovalCard | null>;
  /** Follow approval.update. An expired replay also rechecks the shown computer grant. */
  onCardChange(
    listener: (card: ApprovalCard) => void,
    shown?: ApprovalCard,
    unverified?: () => void,
  ): () => void;
  /** Main's connection to the engine opened (true) or stopped being open (false): a waiting card's
   * keys wait once it has been down for SAY_OUT_OF_REACH_MS. */
  onReach?(listener: (open: boolean) => void): () => void;
  /** The connection dropped; durable work continues while its events are reattached. */
  onLost(listener: () => void): () => void;
}

export interface ComposeCapsule extends CapsulePort {
  /** Whether a point on screen (global points) falls on the capsule. */
  contains(x: number, y: number): boolean;
}

export interface ComposePorts {
  writing: Writing | undefined;
  helper: ComposeHelper;
  capsule: ComposeCapsule;
  openVoice: OpenVoice;
  engine: ComposeEngine;
  clipboard: ClipboardPort;
  escape: EscapePort;
  /** Tab, taken from other apps only while an answer that can be typed in shows. */
  tab: EscapePort;
  /** ⌘J, the door: taken only while an unsettled sheet with a door shows. */
  door?: EscapePort;
  /** Brings Atlas's window up on this press's session (the door). */
  openSession: (session: string) => void;
  /** Rings the window just photographed, so no picture is taken unseen. */
  ring: { show(bounds: Bounds): void };
  /** Brings the main window up on Approvals with this card lit. */
  openApprovals: (card: string) => void;
  /** Why Compose won't listen now (signed out, not set up, Atlas out of reach), as the capsule
   * says it. */
  refusal: () => Refusal | null;
  /** The gesture taught where it happens. */
  teach?: Teaching;
  /**
   * This computer's platform (only a Mac's capture names a field); process.platform when left out.
   */
  platform?: NodeJS.Platform;
  /** Whether the Accessibility switch is on: which look row a press with no window gets. */
  accessibilityOn: () => Promise<boolean>;
  /** Brings Atlas's window up on Connectors (the Connect key). */
  openConnectors: () => void;
  /** Opens the System Settings page the look row's `Allow` names. */
  openSettings: (page: "screen-settings" | "typing-settings") => void;
  /** How many answers have taught "hold the key to ask more", kept on this computer. */
  askMore?: { taught(): number; count(): void };
  /** Whether the Compose key's binding shows the bead at key-down (shared/keys.ts beadAtKeyDown). */
  beadAtKeyDown?: () => boolean;
  /** The press is over or was used up: the gesture forgets any latch. */
  resetGesture: () => void;
  /** Starts a latched hands-free Compose press (after Point picks a screen region) so the next
   * Compose key tap finishes listening. */
  startLatched: () => void;
  newPressId: () => string;
  typingOwner: () => string | null;
  /** The paste keys the user's computer uses, for the notices. */
  pasteKey: PasteKey;
  /** Atlas's own window: the capsule never takes focus, so it can be in front at the press. */
  atlasWindow: AtlasWindowPort;
  /** Each press's timings for its run's Trace (`main/beats.ts`): never what the user said. */
  beat: Beat;
  /** What needs the user, as the main window last said it, for "what needs me?" over any app. */
  needsNow: () => NeedsSummary;
}
