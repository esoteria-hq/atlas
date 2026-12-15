// Home's ask box: the user's words start a new session, and the Session page opens on it.
import { type FormEvent, useRef, useState } from "react";
import { AskFrame, AskSend } from "../../components/ask-frame";
import { DictateKey } from "../../components/voice-keys";
import { PromptField } from "../../components/ui/prompt-field";
import { useChatExtras } from "../../api/chat-extras";
import { appendMarkupPrompt } from "../../lib/image-markup";
import { useNavigator } from "../../store/nav";
import {
  AttachKey,
  FileChips,
  FileDrop,
  startSession,
  startSessionWithFiles,
  useChatStores,
  matchOnePasswordMention,
  OnePasswordMention,
  useMessageFiles,
} from "../session";
import { useModelOff } from "../../api/health";
import { MODEL_OFF_ANSWER, useKeptAsk } from "../page-ask/use-page-ask";

const KEPT_AS = "home";

export function AskBox({ rest = true }: { rest?: boolean } = {}) {
  const { chat, unsent } = useChatStores();
  const navigator = useNavigator();
  const field = useRef<HTMLTextAreaElement | null>(null);
  const [text, setText] = useKeptAsk(KEPT_AS);
  const [caret, setCaret] = useState<number | null>(null);
  const takesFiles = useChatExtras().messageFiles;
  const files = useMessageFiles(unsent, KEPT_AS);
  const [busy, setBusy] = useState(false);
  const ready = text.trim().length > 0 || (takesFiles && files.files.length > 0);
  const modelOff = useModelOff();
  const [held, setHeld] = useState(false);

  const start = async (event: FormEvent) => {
    event.preventDefault();
    if (!ready || busy) return;
    if (modelOff) {
      setHeld(true);
      return;
    }
    setHeld(false);
    const going = takesFiles ? files.files : [];
    if (going.length === 0) {
      if (startSession(chat, navigator, text)) setText("");
      return;
    }
    setBusy(true);
    const went = await startSessionWithFiles(chat, navigator, text, going);
    setBusy(false);
    if (went.kind === "kept") {
      if (went.why) files.keep(went.why);
      return;
    }
    files.clear();
    if (went.kind === "started") setText("");
  };

  return (
    <>
      <AskFrame
        onSubmit={(event) => void start(event)}
        above={
          <>
            {takesFiles && (
              <FileChips
                files={files}
                onAppendText={(prompt) => {
                  const nextText = appendMarkupPrompt(text, prompt);
                  setText(nextText);
                  setCaret(nextText.length);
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
          </>
        }
        attach={takesFiles && <AttachKey onFiles={files.add} disabled={busy} />}
      >
        {takesFiles && <FileDrop onFiles={files.add} onDropped={() => field.current?.focus()} />}
        <PromptField
          ref={field}
          aria-label="Ask Atlas"
          data-ui-anchor="ask"
          data-search-field=""
          placeholder="Talk to Atlas, or type"
          dir="auto"
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setCaret(event.target.selectionStart);
          }}
          onSelect={(event) => setCaret(event.currentTarget.selectionStart)}
          onPaste={takesFiles ? files.onPaste : undefined}
          className="flex-1 self-center py-2 text-base leading-6"
        />
        <DictateKey onWords={(words) => setText(text ? `${text.trimEnd()} ${words}` : words)} />
        <AskSend ready={ready} label="Start" rest={rest} busy={busy} />
      </AskFrame>
      {held && modelOff && (
        <p role="status" className="m-0 -mt-5 text-meta text-ink-2">
          {MODEL_OFF_ANSWER}
        </p>
      )}
    </>
  );
}
