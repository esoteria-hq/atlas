// Where the rep writes to Atlas (old Atlas's steer box): a paper frame in the 760px column. While
// the chat's turn has a Stop (`turns.stopKey`: Atlas at work, something holding it back, or a cloud
// effect awaiting reconciliation), the send key is a solid stop square ("Stopping" once pressed,
// until the engine says the turn moved on), and Escape stops too, though never while words or files
// wait in the box (live 2026-10-22: Escape mid-steer stopped the whole job); once the user types,
// the key is Send again and what they send joins the turn (a correction while a run goes, files and
// all, else new direction for the job). Send is a bare arrow until words wait in the box, then solid
// ink; while the box is empty and nothing runs, the voice keys show beside it (Compose at rest,
// Dictate once the user is in the field).
// While Atlas works the box wears the dot light. What they typed
// but didn't send waits per session. Where this Atlas takes files, they go on the message by the
// + key, a paste or a drop (ComposerFiles.tsx), and go to Atlas before the words do; files Atlas
// refuses stay on the box with the words.
import { type FormEvent, use, useEffect, useRef, useState } from "react";
import type { CanvasSelection, Turn } from "../../../contract/generated";
import { reason } from "../../api";
import { useChatExtras } from "../../api/chat-extras";
import { Icon } from "../../components/icon";
import { useToastFloor } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { PromptField } from "../../components/ui/prompt-field";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { READ_COLUMN } from "../../components/page";
import type { MessageFile, SentFiles, SentWith } from "../../store/chat";
import { ScreenContext } from "../../store/screen";
import { stopKey } from "../../store/turns";
import type { Unsent } from "../../store/unsent";
import { AttachKey, FileChips, FileDrop, useMessageFiles } from "./ComposerFiles";
import { DictateKey } from "../../components/voice-keys";
import { VoiceKeysHint } from "../../components/ask-frame";
import type { BoxHandles } from "./box-handle";
import { focusFree } from "../shell/keep-place";

export function Composer({
  sessionId,
  opened,
  unsent,
  started,
  canSend,
  turn,
  onSend,
  onSendFiles,
  onStop,
  picked = null,
  onUnpick,
  quiet = false,
  placeholder,
  handles,
}: {
  sessionId: string | null;
  /** Bumped each time the user opens this chat, the one already open included (`nav.opened`). */
  opened: number;
  unsent: Unsent;
  /** The session has a question in it: the box asks for a follow-up. */
  started: boolean;
  /** A message can go now: connected and the session loaded, whether or not a run is going. */
  canSend: boolean;
  /** The chat's turn (`turns.ts`), whose Stop the stop square and Escape press. */
  turn: Turn;
  /** False when the message couldn't go; the words then stay in the box. */
  onSend: (text: string, sentWith: SentWith) => boolean;
  /** Sends the files ahead of the message; rejects with Atlas's refusal. */
  onSendFiles: (files: readonly File[]) => Promise<SentFiles>;
  /** Stops the turn; the turn says "stopping" while the Stop is on its way. */
  onStop: () => void;
  /** The part of a Canvas the user pointed at, which the next message is about. */
  picked?: CanvasSelection | null;
  /** The pointed-at part is taken off the message (its x, or sent with it). */
  onUnpick?: () => void;
  /** Something else speaks on this screen (Full with a card waiting, S30): no invitation. */
  quiet?: boolean;
  /** The box's words at rest, when the place says them (a view or a Canvas beside, S31). */
  placeholder?: string;
  /** Where the rest of the page reaches this box: focus it, or fill it while empty (S32, S33). */
  handles?: BoxHandles;
}) {
  const [text, setText] = useUnsent(unsent, sessionId);
  const screen = use(ScreenContext);
  const field = useRef<HTMLTextAreaElement | null>(null);
  // A toast (a refused Stop's among them) rises above the box, never over its keys.
  const box = useRef<HTMLFormElement>(null);
  useToastFloor(box);
  const takesFiles = useChatExtras().messageFiles;
  const files = useMessageFiles(unsent, sessionId);
  const inTheBox = !!text.trim() || files.files.length > 0;
  const key = stopKey(turn);
  useEscapeStops(key, inTheBox, onStop);
  const handOver = useHandOver(sessionId, onSendFiles);
  // Words a view put in the box, and where from: the line over the box until sent or cleared.
  const [from, setFrom] = useState<string | null>(null);
  // Sent or cleared, the view's words have left the box, and its line with them.
  if (from !== null && !text.trim()) setFrom(null);
  const shownFrom = from;
  useEffect(
    () =>
      handles?.attach({
        focus: () => field.current?.focus(),
        put: (words, said) => {
          if (text.trim() || files.files.length > 0 || !canSend) return false;
          setText(words);
          setFrom(said ?? null);
          field.current?.focus();
          return true;
        },
      }),
    [handles, text, files.files.length, canSend, setText],
  );
  // A chat arrives with focus in its composer, and opened again (its rail entry pressed) takes it
  // back there: typing is a chat's one act (Rule C.3). Shift+Tab from here reaches the open card's
  // keys above it. Only by the page's rule (`focusFree`): focus moved since the page changed stays.
  // A new chat learning its id is no arrival, so it takes no focus. The caret goes after the words
  // the box kept, so the next character continues them instead of landing in front (ESO-915).
  useEffect(() => {
    const box = field.current;
    if (!box || !focusFree(box.closest("main"))) return;
    box.focus({ preventScroll: true });
    box.setSelectionRange(box.value.length, box.value.length);
  }, [opened]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (handOver.busy) return;
    if (!text.trim()) {
      field.current?.focus();
      return;
    }
    const words = text;
    let sent: MessageFile[] = [];
    if (files.files.length > 0) {
      const went = await handOver.files(files.files);
      if (went.kind === "refused") {
        files.keep(went.why);
        return;
      }
      if (went.kind === "elsewhere") {
        // They went to the session the rep left: never handed over twice.
        files.clear();
        return;
      }
      sent = went.sent;
    }
    if (!onSend(words, { files: sent, ...(picked && { selection: picked }) })) {
      // Kept with the words: the next send hands them over again.
      if (sent.length > 0) files.keep("Atlas couldn't send that. Try again.");
      return;
    }
    files.clear();
    onUnpick?.();
    // Words typed while the files went stay in the box as the next message, without the sent
    // words they were typed after; a box whose sent words were changed meanwhile stays as it is.
    const now = field.current?.value ?? "";
    setText(now.startsWith(words) ? now.slice(words.length).trimStart() : now);
    unsent.saveText();
  };

  return (
    // R63: the box keeps to the page's reading column. R89: under 900 px, where the page scrolls
    // as one, it stays at the window's foot as the log scrolls under it.
    <div
      className={cn(
        READ_COLUMN,
        "max-[900px]:sticky max-[900px]:bottom-0 max-[900px]:z-[2] max-[900px]:bg-paper-2",
      )}
    >
      <form
        ref={box}
        onSubmit={(event) => void submit(event)}
        autoComplete="off"
        className={cn(
          "group/ask mt-3 mb-4 flex w-full flex-col rounded-[18px] bg-paper-2 shadow-(--shadow-ask) transition-shadow duration-200 field-raise",
        )}
      >
        {shownFrom && <p className="m-0 px-3.5 pt-2.5 text-meta text-ink-3">{shownFrom}</p>}
        {picked && <PickedChip picked={picked} onRemove={onUnpick} />}
        {takesFiles && <FileChips files={files} />}
        {takesFiles && <FileDrop onFiles={files.add} onDropped={() => field.current?.focus()} />}
        <div className={cn("flex items-end gap-2 py-1.5 pr-1.5", takesFiles ? "pl-1.5" : "pl-3.5")}>
          {takesFiles && <AttachKey onFiles={files.add} disabled={!canSend} />}
          <PromptField
            ref={field}
            aria-label="Message Atlas"
            placeholder={placeholder ?? (started ? "Follow up" : "Talk to Atlas, or type")}
            value={text}
            onChange={(event) => {
              setText(event.target.value);
              // Typing in a chat that used the cloud computer: it may be needed again soon. An
              // edit that leaves nothing to send (clearing the box) is not typing.
              if (event.target.value.trim()) screen?.present("typing");
            }}
            onPaste={takesFiles ? files.onPaste : undefined}
            className="flex-1 py-1.5 text-[0.875rem] leading-[22px]"
          />
          <DictateKey
            disabled={!canSend}
            onWords={(words) => setText(text ? `${text.trimEnd()} ${words}` : words)}
          />
          {/* A new chat's invitation above says "and say it" until the first message. */}
          {!inTheBox && key === null && !quiet && <VoiceKeysHint said={started} />}
          <SendKey
            stopKey={key !== null && !inTheBox}
            stopping={key === "stopping"}
            disabled={!canSend || handOver.busy}
            ready={!!text.trim()}
            onStop={onStop}
          />
        </div>
      </form>
    </div>
  );
}

/** The part of a Canvas the message is about: its block and the words it showed, with x. */
export function PickedChip({
  picked,
  onRemove,
}: {
  picked: CanvasSelection;
  onRemove?: () => void;
}) {
  const said = picked.text ? ` · ${picked.text}` : "";
  return (
    <div className="flex items-center gap-2 px-3.5 pt-2.5 text-meta text-ink-2">
      <span className="min-w-0 flex-1 truncate">
        About this part of the Canvas: {picked.block}
        {said}
      </span>
      {onRemove && (
        <Button
          variant="plain"
          size="icon-sm"
          aria-label="Don't point at it"
          title="Don't point at it"
          onClick={onRemove}
          type="button"
        >
          <Icon name="x" size="s" />
        </Button>
      )}
    </div>
  );
}

/** Send, or while Atlas works and the box is empty, a solid stop square ("Stopping" once
 * pressed). */
function SendKey({
  stopKey,
  stopping,
  disabled,
  ready,
  onStop,
}: {
  stopKey: boolean;
  stopping: boolean;
  /** Nothing can go yet, or the files are on their way. */
  disabled: boolean;
  /** Words wait in the box: Send fills with ink. */
  ready: boolean;
  onStop: () => void;
}) {
  return stopKey ? (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      aria-label={stopping ? "Stopping" : "Stop"}
      title={stopping ? "Stopping" : "Stop"}
      disabled={stopping}
      onClick={onStop}
    >
      <Icon name="stop" size="s" />
    </Button>
  ) : (
    // Solid ink once words wait to go.
    <Button
      type="submit"
      variant={ready && !disabled ? "primary" : "ghost"}
      size="icon"
      aria-label="Send"
      title="Send"
      disabled={disabled}
    >
      <Icon name="up" size="s" />
    </Button>
  );
}

/** The box's words, kept per session: another session's own unsent words come back with it, and
 * so do the words of a message Atlas never read (`Unsent.recover`). */
function useUnsent(unsent: Unsent, sessionId: string | null): [string, (text: string) => void] {
  const [text, setText] = useState(() => unsent.get(sessionId));
  const [shownFor, setShownFor] = useState(sessionId);
  if (shownFor !== sessionId) {
    setShownFor(sessionId);
    setText(unsent.get(sessionId));
  }
  useEffect(
    () =>
      unsent.onRecovered((recovered) => {
        if (recovered === sessionId) setText(unsent.get(sessionId));
      }),
    [unsent, sessionId],
  );
  return [
    text,
    (value) => {
      setText(value);
      unsent.set(sessionId, value);
    },
  ];
}

/** Escape stops the turn, including an uncertain cloud effect, without supplying an outcome
 * receipt, before the window hears it as Back; once stopping it only keeps Back from hearing it.
 * With words or files in the box Escape does nothing, so a message half made never stops the job;
 * Escape in another field (renaming a session, searching) stays that field's. */
function useEscapeStops(
  key: ReturnType<typeof stopKey>,
  inTheBox: boolean,
  onStop: () => void,
): void {
  useEffect(() => {
    if (key === null) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.isComposing) return;
      if (event.target instanceof HTMLInputElement) return;
      event.preventDefault();
      event.stopPropagation();
      if (!inTheBox && key === "stop") onStop();
    };
    window.addEventListener("keydown", onKey, { capture: true });
    return () => window.removeEventListener("keydown", onKey, { capture: true });
  }, [key, inTheBox, onStop]);
}

/** How handing a message's files to Atlas went. */
type HandOver =
  | { kind: "here"; sent: MessageFile[] }
  /** The rep opened another session meanwhile, whose box keeps its own words. */
  | { kind: "elsewhere" }
  | { kind: "refused"; why: string };

/** The files on a message, handed to Atlas just before its words, one hand-over at a time. A new
 * session is opened for them, so the page then names it. */
function useHandOver(
  sessionId: string | null,
  sendFiles: (files: readonly File[]) => Promise<SentFiles>,
) {
  const [busy, setBusy] = useState(false);
  // The session this box is showing now; none once the box is gone (the user went elsewhere).
  const here = useRef<string | null | undefined>(sessionId);
  useEffect(() => {
    here.current = sessionId;
    return () => {
      here.current = undefined;
    };
  });
  const files = async (going: File[]): Promise<HandOver> => {
    setBusy(true);
    const sent = await attempt(sendFiles(going));
    // The words go only where the files went (a new chat's session opened for them): the
    // engine refuses another chat's files, and they'd land in the wrong chat.
    const stayed = sent.ok && here.current === sent.value.sessionId;
    setBusy(false);
    if (!sent.ok)
      return { kind: "refused", why: `Atlas couldn't take those files: ${reason(sent.error)}` };
    return stayed ? { kind: "here", sent: sent.value.files } : { kind: "elsewhere" };
  };
  return { busy, files };
}
