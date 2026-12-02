// Home's ask box (old Atlas apps/desktop/src/renderer/views/atlas/HomeScreen.tsx, `.ask`): the user's
// words start a new session, and the Session page opens on it. Start lights up once there are
// words. While Atlas can't be reached the words stay in the box and a toast says why. Where this
// Atlas takes files, they go on the box as on the chat's (the + key, a paste, a drop anywhere on
// Home), wait with the words while the user is elsewhere, and go to the new session ahead of them.
import { type FormEvent, useRef, useState } from "react";
import { AskFrame, AskSend } from "../../components/ask-frame";
import { DictateKey } from "../../components/voice-keys";
import { PromptField } from "../../components/ui/prompt-field";
import { useChatExtras } from "../../api/chat-extras";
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
import { useModelOff } from "../../api/health";
import { MODEL_OFF_ANSWER, useKeptAsk } from "../page-ask/use-page-ask";

/** Where Home's unsent words and files wait (R139). */
const KEPT_AS = "home";

/** `rest`: print the Compose key in the empty box; Home leaves it out while its door line prints
 * the keycaps (R41). */
export function AskBox({ rest = true }: { rest?: boolean } = {}) {
  const { chat, unsent } = useChatStores();
  const navigator = useNavigator();
  const field = useRef<HTMLTextAreaElement | null>(null);
  // R139: the words outlive leaving Home, kept until sent or emptied.
  const [text, setText] = useKeptAsk(KEPT_AS);
  const takesFiles = useChatExtras().messageFiles;
  const files = useMessageFiles(unsent, KEPT_AS);
  // The files are on their way, the words to follow.
  const [busy, setBusy] = useState(false);
  const ready = text.trim().length > 0;
  const modelOff = useModelOff();
  // With the model off the box answers in place and keeps the words (R31).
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
    // Gone with the message, or to the session opened for them: never handed over twice.
    files.clear();
    if (went.kind === "started") setText("");
  };

  // One orb per place: Home's hero orb is Atlas here, so the box draws none.
  return (
    <>
      <AskFrame
        onSubmit={(event) => void start(event)}
        above={takesFiles && <FileChips files={files} />}
        attach={takesFiles && <AttachKey onFiles={files.add} disabled={busy} />}
      >
        {takesFiles && <FileDrop onFiles={files.add} onDropped={() => field.current?.focus()} />}
        <PromptField
          ref={field}
          aria-label="Ask Atlas"
          data-ui-anchor="ask"
          // ArrowUp from Today's first row comes up here (Rule C.8).
          data-search-field=""
          placeholder="Talk to Atlas, or type"
          dir="auto"
          value={text}
          onChange={(event) => setText(event.target.value)}
          onPaste={takesFiles ? files.onPaste : undefined}
          className="flex-1 self-center py-2 text-base leading-6"
        />
        <DictateKey onWords={(words) => setText(text ? `${text.trimEnd()} ${words}` : words)} />
        <AskSend ready={ready} label="Start" rest={rest} busy={busy} />
      </AskFrame>
      {/* Its answer in place, under the box, only once asked (the door line is the box's next
          sibling otherwise). */}
      {held && modelOff && (
        <p role="status" className="m-0 -mt-5 text-meta text-ink-2">
          {MODEL_OFF_ANSWER}
        </p>
      )}
    </>
  );
}
