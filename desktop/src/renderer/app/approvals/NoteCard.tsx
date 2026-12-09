// A note card's body: the words Atlas would add (editable on click while waiting) and who sees it.
import type { NoteAddition, WordsEdits } from "../../../contract/generated";
import { useDraftFields } from "../../store/card-drafts";
import { QUIET, Warnings } from "./card-parts";
import { ClickToEditWords, type InPlaceProps, sendsOnModEnter, useReport } from "./in-place";

function Warning({ note }: { note: NoteAddition }) {
  if (note.shared === false) return <p className={QUIET}>Added at the end of the note</p>;
  return (
    <Warnings
      warnings={[
        note.shared
          ? "Other people can see this note"
          : "Notes won't say whether other people can see this note",
      ]}
    />
  );
}

export function NoteShown({ note }: { note: NoteAddition }) {
  return (
    <div className="flex flex-col gap-2.5">
      <p className="m-0 border-l-2 border-hair pl-3.5 text-body leading-[1.6] whitespace-pre-wrap text-ink-2 [overflow-wrap:anywhere]">
        {note.text}
      </p>
      <Warning note={note} />
    </div>
  );
}

/** The words editable on click while waiting; Approve sends them only when changed. */
export function NoteInPlace({
  note,
  report,
  onSend,
  marked,
}: InPlaceProps & { note: NoteAddition }) {
  const [text, setText] = useDraftFields(note.text);
  const edits: WordsEdits = text === note.text ? {} : { text };
  useReport({ edits, ready: !!text.trim() }, report);
  return (
    <div className="flex flex-col gap-2.5" onKeyDown={sendsOnModEnter(onSend)}>
      <ClickToEditWords
        label="Words to add"
        rows={6}
        value={text}
        changed={marked.includes("Message")}
        onChange={setText}
      />
      <Warning note={note} />
    </div>
  );
}
