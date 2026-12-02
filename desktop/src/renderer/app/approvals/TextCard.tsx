// A text card's body: who a text from the rep's Messages goes to (a person, or a group and its
// people), the text it answers, the Mac it goes from, the files it carries (chips that open beside
// the chat and come off with ✕, as an email card's), and the words, which the rep may edit; the
// words and each file arrive as their own bubbles, which the card says; the words are editable in
// place while it waits. Who it goes to, and a file to add, are changed by asking Atlas again. A
// text keeps words or a file, so the last file of one without words has no ✕, and its Send waits
// for words once every file is off.
import type { ApprovalCard, TextDraft, TextEdits } from "../../../contract/generated";
import { CardFiles, type FilesOff } from "./card-files";
import { useDraftFields } from "../../store/card-drafts";
import { Lines } from "./card-parts";
import { type InPlaceProps, InPlaceWords, sendsOnModEnter, useReport } from "./in-place";

/** How long the text it answers shows before it is cut. */
const ANSWERED_CHARS = 150;

/** The card and its text as the engine shows them, and which of its files it still shows. */
interface TextFaceProps {
  card: ApprovalCard;
  draft: TextDraft;
  off: FilesOff;
}

/** Who it goes to and what it answers, said once (the user, 2026-11-06): a group by its name and
 * how many are in it, never their numbers and addresses, and not the Mac it goes from. */
function Where({ card, draft, off }: TextFaceProps) {
  const files = draft.attached ?? [];
  const people = draft.people.join(", ");
  // An unnamed group's name is its people: said once.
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

/** How many of the text's files still go. */
function filesOn(draft: TextDraft, off: FilesOff): number {
  return (draft.attached ?? []).length - off.takenOff.length;
}

/** `off`, but without ✕ on the last file of a text that has no words: something must go. */
function keepingOne(draft: TextDraft, off: FilesOff): FilesOff {
  return !draft.text.trim() && filesOn(draft, off) <= 1 ? { ...off, takeOff: null } : off;
}

/** That the words and each file arrive apart, as Messages sends them. */
function Bubbles({ words, files }: { words: boolean; files: number }) {
  const said =
    words && files > 0
      ? "The words and each file arrive as separate bubbles."
      : !words && files > 1
        ? "Each file arrives as its own bubble."
        : null;
  return said ? <p className="m-0 text-meta text-ink-3">{said}</p> : null;
}

/** The text as it would go: its files those `off` hasn't taken off. */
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

/** The text as it would go, its words editable in place while it waits, left empty only while a
 * file still goes; Send sends them only when changed. Its files come off with ✕ here too. */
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
