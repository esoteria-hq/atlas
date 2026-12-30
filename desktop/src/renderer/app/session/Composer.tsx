// Where the user writes to Atlas (old Atlas's steer box): a paper frame in the 760px column.
import { type FormEvent, type ReactNode, use, useEffect, useRef, useState } from "react";
import type {
  AttachedCard,
  CanvasSelection,
  CodeSessionView,
  Effort,
  Turn,
} from "../../../contract/generated";
import { reason } from "../../api";
import { useChatExtras } from "../../api/chat-extras";
import { planOfModel } from "../../api/plan-usage";
import { useToastFloor } from "../../components/toast";
import { OrbSeat } from "../../components/orb/OrbSeat";
import { PromptField } from "../../components/ui/prompt-field";
import { attempt } from "../../lib/attempt";
import { appendMarkupPrompt } from "../../lib/image-markup";
import { useCompactComposer } from "../../lib/use-compact-composer";
import { nextFrame } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { READ_COLUMN } from "../../components/page";
import { type MessageFile, type SentFiles, type SentWith, StoppedOpening } from "../../store/chat";
import { useSendWithModEnter } from "../../store/composer-prefs";
import { ScreenContext } from "../../store/screen";
import { heldAnswerIn } from "../../store/question-answers";
import { stopKey } from "../../store/turns";
import type { Unsent } from "../../store/unsent";
import { AttachedCardChip } from "./AttachedCardView";
import { ChatModelPicker } from "./ChatModelPicker";
import {
  CodeComposerInnerControls,
  CodeUnderComposerLine,
  useCodeSessionControls,
} from "./CodeComposerControls";
import { AttachKey, FileChips, FileDrop, useMessageFiles } from "./ComposerFiles";
import { type ChatContextUsage, ComposerUsageRing } from "./ComposerUsageRing";
import { type ComposerVoiceAction, SendKey, VoiceSwitch } from "./composer-controls";
import { PickedChip } from "./PickedChip";
import { matchOnePasswordMention, OnePasswordMention } from "./OnePasswordMention";
import { DictateKey, handleDictateKeyDown, useInlineDictate } from "../../components/voice-keys";
import type { BoxHandle, BoxHandles } from "./box-handle";
import {
  activeEmojiQuery,
  applyEmojiChoice,
  applySmartTypography,
  continueMarkdownLine,
  type EmojiEntry,
} from "./composer-craft";
import {
  activeCodeTrigger,
  applyCodeTrigger,
  CodeAutocompleteMenu,
  type CodeAutocompleteItem,
  codeMenuKey,
  useCodeAutocomplete,
} from "./CodeAutocompleteMenu";
import { EmojiMenu } from "./EmojiMenu";
import { MentionMenu } from "./MentionMenu";
import { activeMention, applyMention, type MentionItem } from "./mention-query";
import { QuoteChip } from "./QuoteChip";
import { formatQuotedSend, type QuotedReply } from "./quote-reply";
import { isSecurityKeyOtp } from "./security-key-otp";
import { SecurityKeyConfirmModal } from "./SecurityKeyConfirmModal";
import { useMentions } from "./use-mentions";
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
  quoted = null,
  onClearQuote,
  onJumpToQuote,
  quiet = false,
  placeholder,
  handles,
  codeSession = null,
  contextUsage = null,
  onDetachRepo,
  centered = false,
  modelOverride = null,
  effortOverride = null,
  onModelChange,
  picker,
  voiceCall,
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
  quoted?: QuotedReply | null | undefined;
  onClearQuote?: (() => void) | undefined;
  onJumpToQuote?: ((messageId: string) => void) | undefined;
  /** A card in the chat waits on the user with a main key of its own: the box's goes quiet. */
  quiet?: boolean | undefined;
  placeholder?: string | undefined;
  handles?: BoxHandles | undefined;
  /** The Atlas Code workspace this chat works in: the box grows its code controls and strip. */
  codeSession?: CodeSessionView | null | undefined;
  contextUsage?: ChatContextUsage | null | undefined;
  onDetachRepo?: (() => void) | undefined;
  /** Centered empty home/new-chat layout: no sticky bottom chrome, elevated sheet shadow. */
  centered?: boolean | undefined;
  modelOverride?: string | null | undefined;
  effortOverride?: Effort | null | undefined;
  onModelChange?:
    ((modelOverride: string | null, effortOverride: Effort | null) => void) | undefined;
  /** Another model picker in the chat's place: a coding thread's, before there is a thread. */
  picker?: ReactNode;
  voiceCall?: ComposerVoiceAction | undefined;
}) {
  const [text, setText] = useUnsent(unsent, sessionId);
  const [caretState, setCaretState] = useState<{ session: string | null; pos: number }>({
    session: sessionId,
    pos: text.length,
  });
  const [dismissedAt, setDismissedAt] = useState<{ session: string | null; start: number } | null>(
    null,
  );
  const [mentionPick, setMentionPick] = useState<{ query: string; index: number }>({
    query: "",
    index: 0,
  });
  const [emojiDismissedAt, setEmojiDismissedAt] = useState<{
    session: string | null;
    start: number;
  } | null>(null);
  const [emojiPick, setEmojiPick] = useState<{ query: string; index: number }>({
    query: "",
    index: 0,
  });
  const [codeDismissedAt, setCodeDismissedAt] = useState<number | null>(null);
  const [codePick, setCodePick] = useState<{ query: string; index: number }>({
    query: "",
    index: 0,
  });
  const [pendingOtp, setPendingOtp] = useState<string | null>(null);
  const sendWithModEnter = useSendWithModEnter();
  const code = useCodeSessionControls(codeSession?.session_id ?? null, onDetachRepo);
  const screen = use(ScreenContext);
  const field = useRef<HTMLTextAreaElement | null>(null);
  const box = useRef<HTMLFormElement>(null);
  useToastFloor(box);
  const takesFiles = useChatExtras().messageFiles;
  const files = useMessageFiles(unsent, sessionId);
  const inTheBox = !!text.trim() || files.files.length > 0;
  const key = stopKey(turn);
  const activeCaret = caretState.session === sessionId ? caretState.pos : text.length;
  // Atlas Code's box completes workspace files (`@`) and skills (`/`) instead of mentions.
  const mention = codeSession ? null : activeMention(text, activeCaret);
  const codeTrigger = codeSession ? activeCodeTrigger(text, activeCaret) : null;
  if (codeDismissedAt !== null && codeTrigger?.start !== codeDismissedAt) setCodeDismissedAt(null);
  const codeShut = codeTrigger?.start === codeDismissedAt;
  const codeAuto = useCodeAutocomplete(sessionId, codeTrigger, !codeShut);
  const codeOpen =
    codeTrigger !== null && !codeShut && (codeAuto.items.length > 0 || codeAuto.loading);
  const codeIndex =
    codeTrigger && codePick.query === codeTrigger.query
      ? Math.min(codePick.index, Math.max(0, codeAuto.items.length - 1))
      : 0;
  const mentionDismissed =
    dismissedAt !== null &&
    dismissedAt.session === sessionId &&
    dismissedAt.start === mention?.start;
  const mentionOpen = mention !== null && !mentionDismissed;
  const mentionItems = useMentions(mention?.query ?? "", mentionOpen);
  const activeIndex =
    mention && mentionPick.query === mention.query
      ? Math.min(mentionPick.index, Math.max(0, mentionItems.length - 1))
      : 0;
  const emojiMatch = mentionOpen || codeOpen ? null : activeEmojiQuery(text, activeCaret);
  const emojiDismissed =
    emojiDismissedAt !== null &&
    emojiDismissedAt.session === sessionId &&
    emojiDismissedAt.start === emojiMatch?.start;
  const emojiOpen = emojiMatch !== null && !emojiDismissed;
  const emojiIndex =
    emojiMatch && emojiPick.query === emojiMatch.query
      ? Math.min(emojiPick.index, Math.max(0, emojiMatch.items.length - 1))
      : 0;
  useEscapeStops(
    key,
    inTheBox,
    onStop,
    mentionOpen || emojiOpen || codeOpen || pendingOtp !== null,
    sessionId,
  );
  const handOver = useHandOver(sessionId, onSendFiles);
  const waitsOnNewChat = handOver.busy && sessionId === null;
  const [from, setFrom] = useState<string | null>(null);
  if (from !== null && !text.trim()) setFrom(null);
  const placed = useRef<string | null>(null);
  useEffect(() => {
    const handle: BoxHandle = {
      focus: () => field.current?.focus(),
      put: (words, said) => {
        // One of Atlas's own starters, untouched, gives way to the next; to a view's words, never.
        const taken = !!text.trim() && (!!said || text !== placed.current);
        if (taken || files.files.length > 0 || !canSend) return false;
        placed.current = said ? null : words;
        setText(words);
        setCaretState({ session: sessionId, pos: words.length });
        setDismissedAt(null);
        setMentionPick({ query: "", index: 0 });
        setFrom(said ?? null);
        field.current?.focus();
        return true;
      },
      ask: (words) => {
        if (!handle.put(words)) return false;
        return !!nextFrame(() => box.current?.requestSubmit());
      },
      stageMarkup: (file, prompt) => {
        if (!takesFiles || !canSend) return false;
        files.add([file]);
        if (prompt?.trim()) {
          const nextText = appendMarkupPrompt(text, prompt);
          setText(nextText);
          setCaretState({ session: sessionId, pos: nextText.length });
        }
        const focusBox = handle.focus;
        focusBox();
        return true;
      },
    };
    return handles?.attach(handle);
  }, [handles, sessionId, text, files, takesFiles, canSend, setText]);
  useEffect(() => {
    const box = field.current;
    if (!box || !focusFree(box.closest("main"))) return;
    box.focus({ preventScroll: true });
    box.setSelectionRange(box.value.length, box.value.length);
  }, [opened]);

  const resetDismissed = (value: string, pos: number) => {
    const nextMention = activeMention(value, pos);
    if (
      dismissedAt &&
      (dismissedAt.session !== sessionId || nextMention?.start !== dismissedAt.start)
    )
      setDismissedAt(null);
    const nextEmoji = activeEmojiQuery(value, pos);
    if (
      emojiDismissedAt &&
      (emojiDismissedAt.session !== sessionId || nextEmoji?.start !== emojiDismissedAt.start)
    )
      setEmojiDismissedAt(null);
  };

  const syncCaret = (element: HTMLTextAreaElement) => {
    const pos = element.selectionStart ?? element.value.length;
    setCaretState({ session: sessionId, pos });
    resetDismissed(element.value, pos);
  };

  const applyEditAndFocus = (nextText: string, nextCaret: number) => {
    setText(nextText);
    setCaretState({ session: sessionId, pos: nextCaret });
    nextFrame(() => {
      const target = field.current;
      if (!target) return;
      target.focus();
      if (target.value === nextText) target.setSelectionRange(nextCaret, nextCaret);
    });
  };

  const pickEmoji = (entry: EmojiEntry) => {
    if (!emojiMatch) return;
    const next = applyEmojiChoice(text, emojiMatch, entry.emoji);
    setEmojiDismissedAt({ session: sessionId, start: emojiMatch.start });
    setEmojiPick({ query: "", index: 0 });
    applyEditAndFocus(next.text, next.caret);
  };

  const pickCode = (item: CodeAutocompleteItem) => {
    if (!codeTrigger) return;
    const next = applyCodeTrigger(text, codeTrigger, item.insert);
    setCodePick({ query: "", index: 0 });
    applyEditAndFocus(next.text, next.caret);
  };

  const pickMention = (item: MentionItem) => {
    if (!mention) return;
    const next = applyMention(text, mention, item.label);
    setDismissedAt({ session: sessionId, start: mention.start });
    setMentionPick({ query: "", index: 0 });
    applyEditAndFocus(next.text, next.caret);
  };

  const dictate = useInlineDictate({
    text,
    setText: (next) => {
      setText(next);
      setCaretState({ session: sessionId, pos: next.length });
    },
    disabled: !canSend,
    fieldRef: field,
  });

  const completeSubmit = async (words: string) => {
    const payload = quoted && words.trim() ? formatQuotedSend(quoted, words) : words;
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
      !onSend(payload, {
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
    if (words.trim()) onClearQuote?.();
    const now = field.current?.value ?? "";
    const remaining = now.startsWith(words) ? now.slice(words.length).trimStart() : now;
    setText(remaining);
    setCaretState({ session: sessionId, pos: remaining.length });
    setDismissedAt(null);
    setMentionPick({ query: "", index: 0 });
    unsent.saveText();
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (handOver.busy) return;
    const words = dictate.listening ? ((await dictate.stop()) ?? "") : text;
    if (!words.trim() && files.files.length === 0) {
      field.current?.focus();
      return;
    }
    if (files.files.length === 0 && isSecurityKeyOtp(words)) {
      setPendingOtp(words);
      return;
    }
    await completeSubmit(words);
  };

  const attachKey = takesFiles && <AttachKey onFiles={files.add} disabled={!canSend} subtle />;
  const dictateKey = <DictateKey controller={dictate} disabled={!canSend} />;
  const sendKey = (
    <SendKey
      canStop={key !== null || waitsOnNewChat}
      stopping={key === "stopping" && !waitsOnNewChat}
      disabled={!canSend || handOver.busy}
      ready={inTheBox || dictate.listening}
      onStop={onStop}
      voiceCall={codeSession ? undefined : voiceCall}
      quiet={quiet}
    />
  );
  const promptField = (
    <PromptField
      ref={field}
      sendWithModEnter={sendWithModEnter}
      aria-label="Message Atlas"
      aria-expanded={mentionOpen || emojiOpen || codeOpen || undefined}
      aria-haspopup={mentionOpen || emojiOpen || codeOpen ? "listbox" : undefined}
      placeholder={
        dictate.listening
          ? dictate.warming
            ? "Warming up speech…"
            : "Listening…"
          : (placeholder ??
            (codeSession
              ? "Ask Atlas Code to read, edit, test, or review… (@file, /skill)"
              : attachedCard
                ? "Ask Atlas about this…"
                : key !== null
                  ? "Add a note, or Esc to stop"
                  : started
                    ? "Follow up"
                    : "Talk to Atlas, or type"))
      }
      value={text}
      onChange={(event) => {
        const rawValue = event.target.value;
        const rawPos = event.target.selectionStart ?? rawValue.length;
        const smart = applySmartTypography(rawValue, rawPos);
        const value = smart ? smart.text : rawValue;
        const pos = smart ? smart.caret : rawPos;
        setText(value);
        setCaretState({ session: sessionId, pos });
        if (smart) {
          nextFrame(() => {
            const target = field.current;
            if (target && target.value === value) target.setSelectionRange(pos, pos);
          });
        }
        resetDismissed(value, pos);
        if (value.trim()) screen?.present("typing");
      }}
      onClick={(event) => syncCaret(event.currentTarget)}
      onKeyUp={(event) => syncCaret(event.currentTarget)}
      onSelect={(event) => syncCaret(event.currentTarget)}
      onBlur={() => {
        if (mention) setDismissedAt({ session: sessionId, start: mention.start });
        if (codeTrigger) setCodeDismissedAt(codeTrigger.start);
        if (emojiMatch) setEmojiDismissedAt({ session: sessionId, start: emojiMatch.start });
      }}
      onKeyDown={(event) => {
        if (handleDictateKeyDown(event, dictate)) return;
        if (emojiOpen && emojiMatch) {
          if (event.key === "Escape") {
            event.preventDefault();
            event.stopPropagation();
            setEmojiDismissedAt({ session: sessionId, start: emojiMatch.start });
            return;
          }
          if (event.key === "ArrowDown" || event.key === "ArrowRight") {
            event.preventDefault();
            setEmojiPick({
              query: emojiMatch.query,
              index: (emojiIndex + 1) % emojiMatch.items.length,
            });
            return;
          }
          if (event.key === "ArrowUp" || event.key === "ArrowLeft") {
            event.preventDefault();
            setEmojiPick({
              query: emojiMatch.query,
              index: (emojiIndex - 1 + emojiMatch.items.length) % emojiMatch.items.length,
            });
            return;
          }
          if (
            (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) ||
            event.key === "Tab"
          ) {
            const chosen = emojiMatch.items[emojiIndex];
            if (chosen) {
              event.preventDefault();
              pickEmoji(chosen);
            }
            return;
          }
        }
        if (codeOpen) {
          const step = codeMenuKey(event, codeIndex, codeAuto.items.length);
          const chosen = codeAuto.items[codeIndex];
          if (step === null || !codeTrigger) return;
          event.preventDefault();
          if (step === "close") event.stopPropagation();
          if (step === "close") setCodeDismissedAt(codeTrigger.start);
          else if (step === "pick") {
            if (chosen) pickCode(chosen);
          } else setCodePick({ query: codeTrigger.query, index: step.index });
          return;
        }
        if (mentionOpen && mention) {
          if (event.key === "Escape") {
            event.preventDefault();
            event.stopPropagation();
            setDismissedAt({ session: sessionId, start: mention.start });
            return;
          }
          if (mentionItems.length === 0) return;
          if (event.key === "ArrowDown") {
            event.preventDefault();
            setMentionPick({
              query: mention.query,
              index: (activeIndex + 1) % mentionItems.length,
            });
            return;
          }
          if (event.key === "ArrowUp") {
            event.preventDefault();
            setMentionPick({
              query: mention.query,
              index: (activeIndex - 1 + mentionItems.length) % mentionItems.length,
            });
            return;
          }
          if (
            (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) ||
            event.key === "Tab"
          ) {
            const chosen = mentionItems[activeIndex];
            if (!chosen) return;
            event.preventDefault();
            pickMention(chosen);
          }
          return;
        }
        if (event.key === "Enter" && !event.nativeEvent.isComposing) {
          const mod = event.metaKey || event.ctrlKey;
          const insertsNewline = sendWithModEnter ? !mod : event.shiftKey && !mod && !event.altKey;
          if (insertsNewline) {
            const target = event.currentTarget;
            const start = target.selectionStart ?? text.length;
            const end = target.selectionEnd ?? start;
            if (start === end) {
              const continued = continueMarkdownLine(text, start);
              if (continued) {
                event.preventDefault();
                applyEditAndFocus(continued.text, continued.caret);
              }
            }
          }
        }
      }}
      onPaste={takesFiles ? files.onPaste : undefined}
      className={cn(
        "block w-full py-[9px] text-[0.875rem] leading-[22px]",
        centered && "min-h-[66px] max-[900px]:min-h-[44px]",
      )}
    />
  );

  const compact = useCompactComposer(field, text, !codeSession && !centered && !dictate.listening);
  const popoverPlacement = centered ? "below" : "above";
  return (
    <div
      data-composer=""
      data-composer-centered={centered ? "" : undefined}
      className={centered ? "w-full" : READ_COLUMN}
    >
      <div className={cn("relative", centered ? "m-0" : "mt-3 mb-4")}>
        {mentionOpen && (
          <div className="absolute right-0 bottom-full left-0 z-30 mb-2">
            <MentionMenu
              open={mentionOpen}
              items={mentionItems}
              activeIndex={activeIndex}
              onHoverIndex={(index) => setMentionPick({ query: mention.query, index })}
              onSelect={pickMention}
              query={mention.query}
            />
          </div>
        )}
        {codeOpen && codeTrigger && (
          <div className="absolute right-0 bottom-full left-0 z-30 mb-2">
            <CodeAutocompleteMenu
              items={codeAuto.items}
              activeIndex={codeIndex}
              kind={codeTrigger.kind}
              loading={codeAuto.loading}
              onPick={pickCode}
              onHover={(index) => setCodePick({ query: codeTrigger.query, index })}
            />
          </div>
        )}
        {emojiOpen && emojiMatch && (
          <div className="absolute right-0 bottom-full left-0 z-30 mb-2">
            <EmojiMenu
              items={emojiMatch.items}
              activeIndex={emojiIndex}
              onHoverIndex={(index) => setEmojiPick({ query: emojiMatch.query, index })}
              onSelect={pickEmoji}
            />
          </div>
        )}
        <form
          ref={box}
          data-composer-layout={compact ? "single-row" : "two-row"}
          onSubmit={(event) => void submit(event)}
          autoComplete="off"
          className={cn(
            "group/ask flex w-full flex-col rounded-[18px] bg-paper-2 transition-shadow duration-200 field-raise",
            centered ? "shadow-sheet" : "shadow-(--shadow-ask)",
          )}
        >
          {from && <p className="m-0 px-3.5 pt-2.5 text-meta text-ink-3">{from}</p>}
          {attachedCard && <AttachedCardChip card={attachedCard} onRemove={onDetachCard} />}
          {quoted && <QuoteChip quote={quoted} onRemove={onClearQuote} onJump={onJumpToQuote} />}
          {picked && <PickedChip picked={picked} onRemove={onUnpick} />}
          {takesFiles && (
            <FileChips
              files={files}
              onAppendText={(prompt) => {
                const nextText = appendMarkupPrompt(unsent.get(sessionId), prompt);
                setText(nextText);
                setCaretState({ session: sessionId, pos: nextText.length });
              }}
            />
          )}
          {matchOnePasswordMention(text, activeCaret) && (
            <OnePasswordMention
              text={text}
              caret={activeCaret}
              onInsert={(nextText, nextCaret) => {
                setText(nextText);
                setCaretState({ session: sessionId, pos: nextCaret });
              }}
            />
          )}
          {takesFiles && <FileDrop onFiles={files.add} onDropped={() => field.current?.focus()} />}
          <div
            className={cn(
              "grid min-w-0 items-center",
              compact
                ? cn("grid-cols-[minmax(0,1fr)_auto] gap-x-1.5 px-2.5 py-2")
                : "grid-cols-[minmax(0,1fr)]",
            )}
          >
            <div
              className={cn(
                "col-start-1 row-start-1 flex min-w-0 items-start gap-1.5",
                !compact && "pt-2 pr-3.5 pb-1.5 pl-2.5",
              )}
            >
              <OrbSeat />
              {promptField}
            </div>
            {codeSession ? (
              <CodeComposerInnerControls
                codeSession={codeSession}
                context={contextUsage}
                onUpdate={code.onUpdate}
                leading={attachKey}
                trailing={
                  <>
                    {dictateKey}
                    {sendKey}
                  </>
                }
              />
            ) : (
              <div
                data-composer-toolbar=""
                className={cn(
                  compact
                    ? "contents"
                    : "col-start-1 row-start-2 flex items-center gap-1.5 px-2.5 pt-1 pb-2",
                )}
              >
                <div
                  className={cn(
                    "flex flex-none items-center gap-1.5",
                    compact ? "col-start-2 row-start-1" : "ml-auto",
                  )}
                >
                  {voiceCall && key === null && (inTheBox || dictate.listening) && (
                    <VoiceSwitch voiceCall={voiceCall} disabled={!canSend || handOver.busy} />
                  )}
                  {/* First, so the place it keeps while it is out of sight is no gap between keys. */}
                  <ComposerUsageRing
                    placement={popoverPlacement}
                    context={contextUsage}
                    runsOn={planOfModel(modelOverride)}
                  />
                  {attachKey}
                  {picker}
                  {onModelChange && (
                    <ChatModelPicker
                      modelOverride={modelOverride}
                      effortOverride={effortOverride}
                      disabled={!canSend}
                      placement={popoverPlacement}
                      onChange={onModelChange}
                    />
                  )}
                  {dictateKey}
                  {sendKey}
                </div>
              </div>
            )}
          </div>
        </form>
        {codeSession && sessionId && (
          <CodeUnderComposerLine
            codeSession={codeSession}
            sessionId={sessionId}
            onUpdate={code.onUpdate}
            onSwitchBranch={code.onSwitchBranch}
            onDetach={code.onDetach}
          />
        )}
      </div>
      {pendingOtp !== null && (
        <SecurityKeyConfirmModal
          onCancel={() => setPendingOtp(null)}
          onSendAnyway={() => {
            const words = pendingOtp;
            setPendingOtp(null);
            void completeSubmit(words);
          }}
        />
      )}
    </div>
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
  mentionOpen: boolean,
  sessionId: string | null,
): void {
  useEffect(() => {
    if (key === null) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.isComposing) return;
      // An answer waiting out its Undo goes first: its card takes this Escape.
      if (heldAnswerIn(sessionId)) return;
      if (event.target instanceof HTMLInputElement) return;
      if (mentionOpen) return;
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
  }, [key, inTheBox, onStop, mentionOpen, sessionId]);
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
