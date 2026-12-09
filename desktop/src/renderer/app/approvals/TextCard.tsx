// A text card's body: clean read-only headers and message text editable on click while it waits.
import type { ApprovalCard, TextDraft, TextEdits } from "../../../contract/generated";
import { CardFiles, type FilesOff } from "./card-files";
import { useDraftFields } from "../../store/card-drafts";
import { Lines } from "./card-parts";
import { ClickToEditWords, type InPlaceProps, sendsOnModEnter, useReport } from "./in-place";

const ANSWERED_CHARS = 150;

interface TextFaceProps {
  card: ApprovalCard;
  draft: TextDraft;
  off: FilesOff;
}

function Where({ draft }: { draft: TextDraft }) {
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
      divided
      lines={[
        ["To", to],
        ["Replying to", draft.replying_to && `${draft.replying_to.sender}: ${cut}`],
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
    <div className="flex flex-col gap-2.5">
      <Where draft={draft} />
      {draft.text && (
        <p className="m-0 border-l-2 border-hair pl-3.5 text-body leading-[1.6] whitespace-pre-wrap text-ink-2 [overflow-wrap:anywhere]">
          {draft.text}
        </p>
      )}
      {filesOn(draft, off) > 0 && (
        <CardFiles card={card} files={draft.attached ?? []} label="Files" off={kept} />
      )}
      <Bubbles words={!!draft.text.trim()} files={filesOn(draft, off)} />
    </div>
  );
}

/** Its words editable on click while it waits, empty only while a file still goes; Send sends them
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
    <div className="flex flex-col gap-2.5" onKeyDown={sendsOnModEnter(onSend)}>
      <Where draft={draft} />
      <ClickToEditWords
        label="Text"
        rows={3}
        placeholder="Add a message"
        value={text}
        changed={marked.includes("Message")}
        onChange={setText}
      />
      {files > 0 && (
        <CardFiles
          card={card}
          files={draft.attached ?? []}
          label="Files"
          off={keepingOne(draft, off)}
        />
      )}
      <Bubbles words={!!text.trim()} files={files} />
    </div>
  );
}
