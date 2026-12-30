// The Work page's one ask box: the words start a chat about any area, as Home's box
// does. A start pressed on an area's tile that wants the rest of its words is held here, its title
// a chip before the field; Return sends both, Escape or the chip lets it go. A start under the
// pointer says its words here before it is pressed.
import { type FormEvent, type KeyboardEvent, type RefObject, useState } from "react";
import { useChatExtras } from "../../api/chat-extras";
import { AskFloat, SayOpen } from "../../components/ask-float";
import { AskFrame, AskSend } from "../../components/ask-frame";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { PromptField } from "../../components/ui/prompt-field";
import { DictateKey, handleDictateKeyDown, useInlineDictate } from "../../components/voice-keys";
import { appendMarkupPrompt } from "../../lib/image-markup";
import { openBox } from "../../store/atlas-box";
import { useNavigator } from "../../store/nav";
import {
  AttachKey,
  FileChips,
  FileDrop,
  startSession,
  startSessionWithFiles,
  useChatStores,
  useMessageFiles,
} from "../session";
import { type BoxState, EMPTY_BOX, escaped, sentFrom } from "./AreaBox";
import type { AreaId } from "./areas";
import { BOX_OFFLINE, letGoOf, START, starterPlaceholder, WORK } from "./work-words";

/** The box's words, the start it holds and the area that start is of. */
interface WorkBoxState extends BoxState {
  area: AreaId | null;
}

export const EMPTY_WORK_BOX: WorkBoxState = { ...EMPTY_BOX, area: null };

export function WorkBox({
  box,
  onBox,
  hint,
  disabled,
  fieldRef,
  onUp,
}: {
  box: WorkBoxState;
  onBox: (box: WorkBoxState) => void;
  /** What the start under the pointer would say. */
  hint: string | null;
  disabled: boolean;
  fieldRef: RefObject<HTMLTextAreaElement | null>;
  /** The arrow up from the field: to the tiles over it. True when it went. */
  onUp: () => boolean;
}) {
  const { chat, unsent } = useChatStores();
  const navigator = useNavigator();
  const takesFiles = useChatExtras().messageFiles;
  const files = useMessageFiles(unsent, "work");
  const [busy, setBusy] = useState(false);
  const setWords = (words: string) => onBox({ ...box, words });
  const dictate = useInlineDictate({
    text: box.words,
    setText: setWords,
    disabled: disabled || busy,
    fieldRef,
  });
  const ready =
    !disabled &&
    (box.words.trim().length > 0 || dictate.listening || (takesFiles && files.files.length > 0));
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || busy) return;
    const spoken = dictate.listening ? ((await dictate.stop()) ?? "") : box.words;
    const going = takesFiles ? files.files : [];
    if (!spoken.trim() && going.length === 0) return;
    const said = sentFrom({ starter: box.starter, words: spoken });
    const from = box.area
      ? { from: { area: box.area, starter: box.starter?.id ?? null } }
      : undefined;
    if (going.length === 0) {
      if (startSession(chat, navigator, said, from)) onBox(EMPTY_WORK_BOX);
      return;
    }
    setBusy(true);
    const went = await startSessionWithFiles(chat, navigator, said, going);
    setBusy(false);
    if (went.kind === "kept") {
      if (went.why) files.keep(went.why);
      return;
    }
    files.clear();
    if (went.kind === "started") onBox(EMPTY_WORK_BOX);
  };
  const keys = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    handleDictateKeyDown(event, dictate);
    if (event.defaultPrevented || event.nativeEvent.isComposing) return;
    if (event.key === "Escape") {
      const next = escaped(box);
      if (next === box) return;
      event.preventDefault();
      event.stopPropagation();
      onBox({ ...next, area: next.starter ? box.area : null });
      return;
    }
    if (event.key !== "ArrowUp" || event.currentTarget.value.includes("\n")) return;
    if (onUp()) event.preventDefault();
  };
  const held = box.starter;
  const placeholder = disabled
    ? BOX_OFFLINE
    : held && !held.whole
      ? starterPlaceholder(held.say)
      : (hint ?? WORK.box);
  return (
    <>
      {/* Beside the box, not in it: a file is taken with the box away too, and opens it. */}
      {takesFiles && !disabled && (
        <FileDrop
          onFiles={files.add}
          onDropped={() => {
            openBox();
            fieldRef.current?.focus();
          }}
        />
      )}
      <AskFloat
        drafted={box.words.trim().length > 0 || files.files.length > 0}
        says={<SayOpen words={hint ?? WORK.asks} />}
      >
        <AskFrame
          onSubmit={(event) => void submit(event)}
          above={
            takesFiles && (
              <FileChips
                files={files}
                onAppendText={(prompt) => setWords(appendMarkupPrompt(box.words, prompt))}
              />
            )
          }
        >
          {held && (
            <Button
              type="button"
              variant="start"
              size="sm"
              data-held-start=""
              aria-label={letGoOf(held.title)}
              title={letGoOf(held.title)}
              onClick={() => {
                onBox({ ...EMPTY_WORK_BOX, words: held.whole ? "" : box.words });
                fieldRef.current?.focus();
              }}
              className="mb-[5px] max-w-[220px] self-end"
            >
              <span className="min-w-0 truncate">{held.title}</span>
              <Icon name="x" size="xs" className="flex-none text-ink-3" />
            </Button>
          )}
          <PromptField
            ref={fieldRef}
            aria-label={WORK.boxName}
            data-search-field=""
            placeholder={
              dictate.listening
                ? dictate.warming
                  ? "Warming up speech…"
                  : "Listening…"
                : placeholder
            }
            disabled={disabled}
            dir="auto"
            value={box.words}
            onChange={(event) => setWords(event.target.value)}
            onKeyDown={keys}
            onPaste={takesFiles && !disabled ? files.onPaste : undefined}
            className="flex-1 self-center py-2 text-base leading-6"
          />
          {!disabled && (
            <span className="flex h-10 flex-none items-center empty:hidden">
              {takesFiles && <AttachKey onFiles={files.add} disabled={disabled || busy} subtle />}
              {/* The field listens at its key; its own is here only to stop it. */}
              {dictate.listening && <DictateKey controller={dictate} disabled={busy} />}
            </span>
          )}
          <AskSend ready={ready} label={START} busy={busy} />
        </AskFrame>
      </AskFloat>
    </>
  );
}
