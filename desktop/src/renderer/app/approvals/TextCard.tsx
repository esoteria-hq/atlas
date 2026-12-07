// A text card's body: who a text from the user's Messages goes to, what it answers, and its words.
import type { ApprovalCard, TextDraft, TextEdits } from "../../../contract/generated";
import { CardFiles, type FilesOff } from "./card-files";
import { useDraftFields } from "../../store/card-drafts";
import { Lines } from "./card-parts";
import { type InPlaceProps, InPlaceWords, sendsOnModEnter, useReport } from "./in-place";

const ANSWERED_CHARS = 150;

interface TextFaceProps {
  card: ApprovalCard;
  draft: TextDraft;
  off: FilesOff;
}

function Where({ card, draft, off }: TextFaceProps) {
  const files = draft.attached ?? [];
  const people = draft.people.join(", ");
  const to = !draft.group
    ? draft.to
    : draft.to === people
      ? `${people} (a group)`
      : `${draft.to} (a group of ${draft.people.length})`;
  const answered = draft.replying_to?.text ?? "";
  const cut =
    answered.length > ANSWERED_CHARS ? `${answered.slice(0, ANSWERED_CHARS - 1)}…` : answered;
  return (
    <Lines
      lines={[
        ["To", to],
        ["Replying to", draft.replying_to && `${draft.replying_to.sender}: ${cut}`],
        [
          "Files",
          files.length > off.takenOff.length && (
            <CardFiles card={card} files={files} label="Files" off={off} />
          ),
        ],
      ]}
    />
  );
}

function filesOn(draft: TextDraft, off: FilesOff): number {
  return (draft.attached ?? []).length - off.takenOff.length;
}

function keepingOne(draft: TextDraft, off: FilesOff): FilesOff {
  return !draft.text.trim() && filesOn(draft, off) <= 1 ? { ...off, takeOff: null } : off;
}

function Bubbles({ words, files }: { words: boolean; files: number }) {
  const said =
    words && files > 0
      ? "The words and each file arrive as separate bubbles."
      : !words && files > 1
        ? "Each file arrives as its own bubble."
        : null;
  return said ? <p className="m-0 text-meta text-ink-3">{said}</p> : null;
}

export function TextShown({ card, draft, off }: TextFaceProps) {
  const kept = keepingOne(draft, off);
  return (
    <div className="flex flex-col gap-1">
      <Where card={card} draft={draft} off={kept} />
      {draft.text && <p className="mt-2 whitespace-pre-wrap">{draft.text}</p>}
      <Bubbles words={!!draft.text.trim()} files={filesOn(draft, off)} />
    </div>
  );
}

/** Its words editable in place while it waits, empty only while a file still goes; Send sends them
 * only when changed. */
export function TextInPlace({
  card,
  draft,
  off,
  report,
  onSend,
  marked,
}: TextFaceProps & InPlaceProps) {
  const [text, setText] = useDraftFields(draft.text);
  const files = filesOn(draft, off);
  const edits: TextEdits = text === draft.text ? {} : { text };
  useReport({ edits, ready: files > 0 || !!text.trim() }, report);
  return (
    <div className="flex flex-col gap-2" onKeyDown={sendsOnModEnter(onSend)}>
      <Where card={card} draft={draft} off={keepingOne(draft, off)} />
      <InPlaceWords
        label="Text"
        rows={2}
        value={text}
        changed={marked.includes("Message")}
        onChange={setText}
      />
      <Bubbles words={!!text.trim()} files={files} />
    </div>
  );
}
