// Home's ask box: Design 1 two-row rounded composer whose words start a new direct chat.
import { type FormEvent, useRef, useState } from "react";
import type { Effort } from "../../../contract/generated";
import { useChatExtras } from "../../api/chat-extras";
import { useModelOff } from "../../api/health";
import { planOfModel } from "../../api/plan-usage";
import { AskFloat } from "../../components/ask-float";
import { Icon } from "../../components/icon";
import { OrbSeat } from "../../components/orb/OrbSeat";
import { Button } from "../../components/ui/button";
import { PromptField } from "../../components/ui/prompt-field";
import { DictateKey, handleDictateKeyDown, useInlineDictate } from "../../components/voice-keys";
import { appendMarkupPrompt } from "../../lib/image-markup";
import { openBox } from "../../store/atlas-box";
import { useNavigator } from "../../store/nav";
import { MODEL_OFF_ANSWER, useKeptAsk } from "../page-ask/use-page-ask";
import {
  AttachKey,
  ChatModelPicker,
  ComposerUsageRing,
  FileChips,
  FileDrop,
  isSecurityKeyOtp,
  matchOnePasswordMention,
  OnePasswordMention,
  SecurityKeyConfirmModal,
  startSession,
  startSessionWithFiles,
  useChatStores,
  useMessageFiles,
} from "../session";

const KEPT_AS = "home";

export function AskBox() {
  const { chat, unsent } = useChatStores();
  const navigator = useNavigator();
  const field = useRef<HTMLTextAreaElement | null>(null);
  const [text, setText] = useKeptAsk(KEPT_AS);
  const [caret, setCaret] = useState<number | null>(null);
  const [modelOverride, setModelOverride] = useState<string | null>(null);
  const [effortOverride, setEffortOverride] = useState<Effort | null>(null);
  const takesFiles = useChatExtras().messageFiles;
  const files = useMessageFiles(unsent, KEPT_AS);
  const [busy, setBusy] = useState(false);
  const dictate = useInlineDictate({
    text,
    setText: (next) => {
      setText(next);
      setCaret(next.length);
    },
    disabled: busy,
    fieldRef: field,
  });
  const ready =
    text.trim().length > 0 || dictate.listening || (takesFiles && files.files.length > 0);
  const modelOff = useModelOff();
  const [held, setHeld] = useState(false);
  const [pendingOtp, setPendingOtp] = useState<string | null>(null);

  const completeStart = async (words: string, going: File[]) => {
    const overrides = { modelOverride, effortOverride };
    if (going.length === 0) {
      if (startSession(chat, navigator, words, overrides)) setText("");
      return;
    }
    setBusy(true);
    const went = await startSessionWithFiles(chat, navigator, words, going, overrides);
    setBusy(false);
    if (went.kind === "kept") {
      if (went.why) files.keep(went.why);
      return;
    }
    files.clear();
    if (went.kind === "started") setText("");
  };

  const start = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || busy) return;
    if (modelOff) {
      setHeld(true);
      return;
    }
    setHeld(false);
    const words = dictate.listening ? ((await dictate.stop()) ?? "") : text;
    const going = takesFiles ? files.files : [];
    if (!words.trim() && going.length === 0) return;
    if (going.length === 0 && isSecurityKeyOtp(words)) {
      setPendingOtp(words);
      return;
    }
    await completeStart(words, going);
  };

  return (
    <>
      {/* Beside the box, not in it: a file is taken with the box away too, and opens it. */}
      {takesFiles && (
        <FileDrop
          onFiles={files.add}
          onDropped={() => {
            openBox();
            field.current?.focus();
          }}
        />
      )}
      <AskFloat here drafted={ready}>
        <form
          data-composer-layout="two-row"
          onSubmit={(event) => void start(event)}
          autoComplete="off"
          className="group/ask flex w-full flex-col rounded-[18px] bg-paper-2 shadow-(--shadow-ask) transition-shadow duration-200 field-raise"
        >
          {takesFiles && (
            <FileChips
              files={files}
              onAppendText={(prompt) => {
                setText((current) => appendMarkupPrompt(current, prompt));
                setCaret(null);
              }}
            />
          )}
          {matchOnePasswordMention(text, caret ?? text.length) && (
            <OnePasswordMention
              text={text}
              caret={caret}
              onInsert={(nextText, nextCaret) => {
                setText(nextText);
                setCaret(nextCaret);
              }}
            />
          )}
          <div className="flex items-start gap-1.5 pt-2 pr-3.5 pb-1.5 pl-2.5">
            <OrbSeat />
            <PromptField
              ref={field}
              aria-label="Ask Atlas"
              data-ui-anchor="ask"
              data-search-field=""
              placeholder={
                dictate.listening
                  ? dictate.warming
                    ? "Warming up speech…"
                    : "Listening…"
                  : "Talk to Atlas, or type"
              }
              dir="auto"
              value={text}
              onChange={(event) => {
                setText(event.target.value);
                setCaret(event.target.selectionStart);
              }}
              onKeyDown={(event) => {
                handleDictateKeyDown(event, dictate);
              }}
              onSelect={(event) => setCaret(event.currentTarget.selectionStart)}
              onPaste={takesFiles ? files.onPaste : undefined}
              className="w-full py-2 text-base leading-6"
            />
          </div>
          <div data-composer-toolbar="" className="flex items-center gap-1.5 px-2.5 pt-1 pb-2">
            <div className="ml-auto flex items-center gap-1.5">
              {takesFiles && <AttachKey onFiles={files.add} disabled={busy} subtle />}
              <ComposerUsageRing runsOn={planOfModel(modelOverride)} />
              <ChatModelPicker
                modelOverride={modelOverride}
                effortOverride={effortOverride}
                disabled={busy}
                onChange={(model, effort) => {
                  setModelOverride(model);
                  setEffortOverride(effort);
                }}
              />
              <DictateKey controller={dictate} disabled={busy} />
              <Button
                type="submit"
                variant="primary"
                size="icon"
                aria-label="Start"
                title="Start"
                disabled={!ready || busy}
              >
                <Icon name="up" size="m" />
              </Button>
            </div>
          </div>
        </form>
        {held && modelOff && (
          <p role="status" className="m-0 -mt-5 text-meta text-ink-2">
            {MODEL_OFF_ANSWER}
          </p>
        )}
      </AskFloat>
      {pendingOtp !== null && (
        <SecurityKeyConfirmModal
          onCancel={() => setPendingOtp(null)}
          onSendAnyway={() => {
            const words = pendingOtp;
            setPendingOtp(null);
            void completeStart(words, []);
          }}
        />
      )}
    </>
  );
}
