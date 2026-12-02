// One Dictate take at a time: the listening press (../listening.ts), then its words typed where
// the rep was and the outcome reported to the server.
import type { Connection } from "../connection";
import type { TakeOutcome } from "../../contract/generated";
import {
  type CapsulePort,
  type CapsuleView,
  type EscapePort,
  Listening,
  type MicEvent,
  type OpenVoice as OpenListeningVoice,
  type PressChecks,
  type Teaching,
  type VoiceHandlers,
  type VoiceTake as ListeningVoice,
} from "../listening";
import type { GestureAction } from "../hotkeys";
import { DictateRecovery } from "./recovery";
import { deliver, deliveredView, type PasteKey } from "./deliver";

export type { CapsulePort, CapsuleView, EscapePort, MicEvent, VoiceHandlers };

export type InsertResult =
  | "typed"
  | "no_focused_field"
  | "not_insertable"
  | "accessibility_denied"
  /** Windows: the front window runs as administrator and drops whatever Atlas types or pastes. */
  | "elevated_window"
  | "target_changed";

export interface DictateHelper extends PressChecks {
  insertText(options: { text: string; target?: string }): Promise<InsertResult>;
  paste(target?: string): Promise<boolean>;
}

export interface VoiceTake extends ListeningVoice {
  reportOutcome(outcome: TakeOutcome): void;
}

export type OpenVoice = OpenListeningVoice<VoiceTake>;

export interface ClipboardPort<Snapshot = unknown> {
  snapshot(): Promise<Snapshot>;
  readText(): Promise<string>;
  writeText(text: string): Promise<void>;
  restore(snapshot: Snapshot): Promise<void>;
}

export interface TakePorts {
  helper: DictateHelper;
  connection(): Connection | null;
  capsule: CapsulePort;
  openVoice: OpenVoice;
  clipboard: ClipboardPort;
  escape: EscapePort;
  /** The take is over, however it ended: the gesture forgets any latch. */
  onTakeEnded: () => void;
  newTakeId: () => string;
  /** The gesture taught where it happens (P11). */
  teach?: Teaching;
  /** Whether the Dictate key's binding shows the bead at key-down (shared/keys.ts beadAtKeyDown):
   * never on fn. */
  beadAtKeyDown?: () => boolean;
  /** The paste keys the notices name; ⌘V when not given. */
  pasteKey?: PasteKey;
}

/** Runs one Dictate take at a time from the gesture's actions; the text is typed the moment
 * the rep lets go, with no answer in between. */
export class TakeController {
  private readonly listening: Listening<VoiceTake>;
  private delivery: object | undefined;
  private readonly recovery: DictateRecovery;
  private recordingConnection: Connection | null = null;

  constructor(ports: TakePorts) {
    this.recovery = new DictateRecovery(ports);
    this.listening = new Listening<VoiceTake>({
      ...ports,
      newPressId: ports.newTakeId,
      onTakeEnded: () => {
        ports.capsule.pressOver?.();
        ports.onTakeEnded();
        if (this.recovery.active) ports.escape.arm(() => this.closePressed());
      },
      // Never dead air: the bead holds, the orb thinking, until the words land (P4).
      released: () => ports.capsule.show({ kind: "working", going: false, line: null }),
      prepared: () => {
        this.recordingConnection = ports.connection();
      },
      heardNothing: (voice) => voice.reportOutcome("empty"),
      interrupted: ({ text, app, audio }) =>
        this.recovery.keep({
          text,
          app,
          audio,
          connection: this.recordingConnection,
          notice: "Some words may be missing.",
        }),
      heard: async (text, app, voice) => {
        const delivering = {};
        this.delivery = delivering;
        const delivery = await deliver({
          text,
          appAtStart: app,
          helper: ports.helper,
          clipboard: ports.clipboard,
          paste: ports.pasteKey,
          active: () => this.delivery === delivering,
        });
        if (this.delivery !== delivering || !delivery) return;
        this.delivery = undefined;
        if (delivery.outcome === null) {
          ports.capsule.cue("error");
          this.recovery.keep({ text, notice: delivery.notice });
          return;
        }
        voice.reportOutcome(delivery.outcome);
        ports.capsule.cue(delivery.outcome === "left_on_clipboard" ? "clipboard" : "success");
        ports.capsule.show(deliveredView(delivery, ports.pasteKey ?? "⌘V"));
      },
    });
  }

  /** A take is going: listening, or its text being typed. */
  get busy(): boolean {
    return this.listening.busy || this.recovery.busy;
  }

  get state() {
    return this.recovery.busy ? "working" : this.listening.state;
  }

  get recovering(): boolean {
    return this.recovery.active;
  }

  handle(action: GestureAction): void {
    if (this.recovery.busy) return;
    if (action.kind === "prepare" && !this.listening.busy) this.closePressed();
    this.listening.handle(action);
  }

  /** Drop the take in flight, if any: nothing is typed. Esc, sleep and screen lock land here. */
  cancel(): void {
    this.closePressed();
    this.delivery = undefined;
    this.listening.cancel();
  }

  micEvent(event: MicEvent): void {
    this.listening.micEvent(event);
  }

  closePressed(): void {
    this.recovery.close();
  }
  copyPressed(selected?: string): void {
    this.recovery.copy(selected);
  }
  retryPressed(): void {
    this.recovery.retry();
  }
}
