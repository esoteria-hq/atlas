// Where the user writes to Atlas (old Atlas's steer box): a paper frame in the 760px column.
import { type FormEvent, use, useEffect, useRef, useState } from "react";
import type { AttachedCard, CanvasSelection, Turn } from "../../../contract/generated";
import { reason } from "../../api";
import { useChatExtras } from "../../api/chat-extras";
import { Icon } from "../../components/icon";
import { useToastFloor } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { PromptField } from "../../components/ui/prompt-field";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { READ_COLUMN } from "../../components/page";
import { type MessageFile, type SentFiles, type SentWith, StoppedOpening } from "../../store/chat";
import { ScreenContext } from "../../store/screen";
import { stopKey } from "../../store/turns";
import type { Unsent } from "../../store/unsent";
import { AttachedCardChip } from "./AttachedCardView";
import { AttachKey, FileChips, FileDrop, useMessageFiles } from "./ComposerFiles";
import { OnePasswordMention } from "./OnePasswordMention";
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
  attachedCard = null,
  onDetachCard,
  quiet = false,
  placeholder,
  handles,
}: {
  sessionId: string | null;
  opened: number;
  unsent: Unsent;
  started: boolean;
  canSend: boolean;
  turn: Turn;
  onSend: (text: string, sentWith: SentWith) => boolean;
  onSendFiles: (files: readonly File[]) => Promise<SentFiles>;
  onStop: () => void;
  picked?: CanvasSelection | null | undefined;
  onUnpick?: (() => void) | undefined;
  attachedCard?: AttachedCard | null | undefined;
  onDetachCard?: (() => void) | undefined;
  quiet?: boolean | undefined;
  placeholder?: string | undefined;
  handles?: BoxHandles | undefined;
}) {
  const [text, setText] = useUnsent(unsent, sessionId);
  const [caret, setCaret] = useState<number | null>(null);
  const screen = use(ScreenContext);
  const field = useRef<HTMLTextAreaElement | null>(null);
  const box = useRef<HTMLFormElement>(null);
  useToastFloor(box);
  const takesFiles = useChatExtras().messageFiles;
  const files = useMessageFiles(unsent, sessionId);
  const inTheBox = !!text.trim() || files.files.length > 0;
  const key = stopKey(turn);
  useEscapeStops(key, inTheBox, onStop);
  const handOver = useHandOver(sessionId, onSendFiles);
  const waitsOnNewChat = handOver.busy && sessionId === null;
  const [from, setFrom] = useState<string | null>(null);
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
  useEffect(() => {
    const box = field.current;
    if (!box || !focusFree(box.closest("main"))) return;
    box.focus({ preventScroll: true });
    box.setSelectionRange(box.value.length, box.value.length);
  }, [opened]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (handOver.busy) return;
    if (!text.trim() && files.files.length === 0) {
      field.current?.focus();
      return;
    }
    const words = text;
    let sent: MessageFile[] = [];
    if (files.files.length > 0) {
      const went = await handOver.files(files.files);
      if (went.kind === "stopped") return;
      if (went.kind === "refused") {
        files.keep(went.why);
        return;
      }
      if (went.kind === "elsewhere") {
        files.clear();
        return;
      }
      sent = went.sent;
    }
    if (
      !onSend(words, {
        files: sent,
        ...(picked && { selection: picked }),
        ...(attachedCard && { card: attachedCard }),
      })
    ) {
      if (sent.length > 0) files.keep("Atlas couldn't send that. Try again.");
      return;
    }
    files.clear();
    onUnpick?.();
    const now = field.current?.value ?? "";
    setText(now.startsWith(words) ? now.slice(words.length).trimStart() : now);
    unsent.saveText();
  };

  return (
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
        {attachedCard && <AttachedCardChip card={attachedCard} onRemove={onDetachCard} />}
        {picked && <PickedChip picked={picked} onRemove={onUnpick} />}
        {takesFiles && <FileChips files={files} />}
        <OnePasswordMention
          text={text}
          caret={caret}
          onInsert={(nextText, nextCaret) => {
            setText(nextText);
            setCaret(nextCaret);
          }}
        />
        {takesFiles && <FileDrop onFiles={files.add} onDropped={() => field.current?.focus()} />}
        <div className={cn("flex items-end gap-2 py-1.5 pr-1.5", takesFiles ? "pl-1.5" : "pl-3.5")}>
          {takesFiles && <AttachKey onFiles={files.add} disabled={!canSend} />}
          <PromptField
            ref={field}
            aria-label="Message Atlas"
            placeholder={
              placeholder ??
              (attachedCard
                ? "Ask Atlas about this…"
                : key !== null
                  ? "Add a note, or Esc to stop"
                  : started
                    ? "Follow up"
                    : "Talk to Atlas, or type")
            }
            value={text}
            onChange={(event) => {
              setText(event.target.value);
              setCaret(event.target.selectionStart);
              if (event.target.value.trim()) screen?.present("typing");
            }}
            onSelect={(event) => setCaret(event.currentTarget.selectionStart)}
            onPaste={takesFiles ? files.onPaste : undefined}
            className="flex-1 py-1.5 text-[0.875rem] leading-[22px]"
          />
          <DictateKey
            disabled={!canSend}
            onWords={(words) => setText(text ? `${text.trimEnd()} ${words}` : words)}
          />
          {!inTheBox && key === null && !quiet && <VoiceKeysHint said={started} />}
          <SendKey
            canStop={key !== null || waitsOnNewChat}
            stopping={key === "stopping" && !waitsOnNewChat}
            disabled={!canSend || handOver.busy}
            ready={inTheBox}
            onStop={onStop}
          />
        </div>
      </form>
    </div>
  );
}

export function PickedChip({
  picked,
  onRemove,
}: {
  picked: CanvasSelection;
  onRemove?: (() => void) | undefined;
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

function SendKey({
  canStop,
  stopping,
  disabled,
  ready,
  onStop,
}: {
  canStop: boolean;
  stopping: boolean;
  disabled: boolean;
  ready: boolean;
  onStop: () => void;
}) {
  const showSend = !canStop || (ready && !stopping && !disabled);
  return (
    <>
      {canStop && (
        <Button
          type="button"
          variant={showSend ? "quiet" : "primary"}
          size="icon"
          aria-label={stopping ? "Stopping" : "Stop"}
          title={stopping ? "Stopping" : "Stop (Esc)"}
          disabled={stopping}
          onClick={(event) => {
            // A Stop that ends at once turns this key into Send before the click is done, which
            // would send the box.
            event.preventDefault();
            onStop();
          }}
        >
          <Icon name="stop" size="s" />
        </Button>
      )}
      {showSend && (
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
      )}
    </>
  );
}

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
      if (
        document.querySelector(
          '[role="dialog"], [role="alertdialog"], [data-slot="dialog-content"]',
        )
      )
        return;
      event.preventDefault();
      event.stopPropagation();
      if (!inTheBox && key === "stop") onStop();
    };
    window.addEventListener("keydown", onKey, { capture: true });
    return () => window.removeEventListener("keydown", onKey, { capture: true });
  }, [key, inTheBox, onStop]);
}

type HandOver =
  | { kind: "here"; sent: MessageFile[] }
  | { kind: "elsewhere" }
  | { kind: "refused"; why: string }
  /** The user stopped the new chat they were going to, or left it: the box stays as it was. */
  | { kind: "stopped" };

function useHandOver(
  sessionId: string | null,
  sendFiles: (files: readonly File[]) => Promise<SentFiles>,
) {
  const [busy, setBusy] = useState(false);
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
    const stayed = sent.ok && here.current === sent.value.sessionId;
    setBusy(false);
    if (!sent.ok && sent.error instanceof StoppedOpening) return { kind: "stopped" };
    if (!sent.ok)
      return { kind: "refused", why: `Atlas couldn't take those files: ${reason(sent.error)}` };
    return stayed ? { kind: "here", sent: sent.value.files } : { kind: "elsewhere" };
  };
  return { busy, files };
}
