// One Dictate take at a time: the listening press, then its words typed where the user was.
import type { Writing } from "./writing";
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
import {
  deliver,
  deliveredView,
  type PasteKey,
  prefersPaste,
  rememberPastePreferred,
} from "./deliver";

/** The line once a take's last words take a while to be heard. */
const STILL_HEARING = "Still hearing you…";

export type { CapsulePort, CapsuleView, EscapePort, MicEvent, VoiceHandlers };

export type InsertResult =
  | "typed"
  | "no_focused_field"
  | "not_insertable"
  | "accessibility_denied"
  /** Windows: the front window runs as administrator and drops whatever Atlas types or pastes. */
  | "elevated_window"
  | "target_changed";

export type PasteResult =
  "pasted" | "accessibility_denied" | "elevated_window" | "target_changed" | "failed";

export interface DictateHelper extends PressChecks {
  insertText(options: { text: string; target?: string }): Promise<InsertResult>;
  paste(target?: string): Promise<PasteResult>;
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
  writing?: Writing;
  helper: DictateHelper;
  connection(): Connection | null;
  capsule: CapsulePort;
  openVoice: OpenVoice;
  clipboard: ClipboardPort;
  escape: EscapePort;
  onTakeEnded: () => void;
  newTakeId: () => string;
  teach?: Teaching;
  /**
   * Whether the Dictate key's binding shows the bead at key-down (`beadAtKeyDown`): never on fn.
   */
  beadAtKeyDown?: () => boolean;
  /** The paste keys the notices name; ⌘V when not given. */
  pasteKey?: PasteKey;
}

/** Runs one Dictate take at a time; the text is typed the moment the user lets go. */
export class TakeController {
  private readonly listening: Listening<VoiceTake>;
  private delivery: object | undefined;
  private readonly recovery: DictateRecovery;
  private recordingConnection: Connection | null = null;

  readonly writing: Writing | undefined;

  constructor(ports: TakePorts) {
    this.writing = ports.writing;
    this.recovery = new DictateRecovery(ports);
    this.listening = new Listening<VoiceTake>({
      ...ports,
      newPressId: ports.newTakeId,
      ...(ports.writing && { mode: "dictate" as const }),
      onTakeEnded: (end) => {
        if (end.kind !== "heard") ports.writing?.close();
        else ports.writing?.arm();
        ports.capsule.pressOver?.();
        ports.onTakeEnded();
        if (this.recovery.active) ports.escape.arm(() => this.closePressed());
      },
      released: () =>
        ports.capsule.show({
          kind: "working",
          ...(ports.writing && { mode: "dictate" as const }),
          going: false,
          line: null,
        }),
      stillHearing: () =>
        ports.capsule.show({
          kind: "working",
          ...(ports.writing && { mode: "dictate" as const }),
          going: false,
          line: STILL_HEARING,
          escNow: true,
        }),
      prepared: () => {
        this.recordingConnection = ports.connection();
        ports.writing?.begin();
      },
      heardNothing: (voice) => voice.reportOutcome("empty"),
      interrupted: ({ text, app, audio }) =>
        this.recovery.keep({
          text,
          app,
          ...(audio !== undefined && { audio }),
          connection: this.recordingConnection,
          notice: "Some words may be missing.",
        }),
      heard: async (text, app, voice) => {
        if (ports.writing) {
          ports.escape.arm(() => this.cancel());
          const went = await ports.writing.finish(text, app, prefersPaste(ports.helper, app));
          if (went === "typed") voice.reportOutcome("typed");
          else if (went === "kept") voice.cancel();
          if (went === "typed" || went === "kept") return;
          // The same edit once more could put the words in twice, when a slow app shows the first.
          if (went === "dropped") rememberPastePreferred(ports.helper, app);
          // A terminal, Firefox, or an editor inside another app. Nothing was written, so the words
          // go in as they do on every other computer, by a paste the app itself takes.
          ports.escape.arm(() => this.cancel());
          ports.capsule.show({ kind: "working", mode: "dictate", going: false, line: null });
        }
        const delivering = {};
        this.delivery = delivering;
        const delivery = await deliver({
          text,
          appAtStart: app,
          helper: ports.helper,
          clipboard: ports.clipboard,
          ...(ports.pasteKey !== undefined && { paste: ports.pasteKey }),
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

  get busy(): boolean {
    return this.listening.busy || this.recovery.busy;
  }

  get state() {
    return this.recovery.busy ? "working" : this.listening.state;
  }

  get recovering(): boolean {
    return this.recovery.active || this.writing?.active === true;
  }

  handle(action: GestureAction): void {
    if (this.recovery.busy) return;
    if (action.kind === "prepare" && !this.listening.busy) {
      this.keepWords();
      this.closePressed();
    }
    this.listening.handle(action);
  }

  /** The Mac locks or the user signs out. */
  forget(): void {
    this.cancel();
    this.writing?.forget();
  }

  keepWords(): void {
    this.writing?.keepWords();
  }

  cancel(): void {
    this.closePressed();
    this.delivery = undefined;
    this.listening.cancel();
  }

  micEvent(event: MicEvent): void {
    this.listening.micEvent(event);
  }

  closePressed(): void {
    this.writing?.close();
    this.recovery.close();
  }
  copyPressed(selected?: string): void {
    this.recovery.copy(selected);
  }
  retryPressed(): void {
    this.recovery.retry();
  }
}
