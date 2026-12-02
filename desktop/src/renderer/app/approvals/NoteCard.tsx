// A note card's body: the note others can see that Atlas would add to, where it is, the Mac that
// adds the words, and the words themselves, which the rep may edit; the note is changed by asking
// Atlas again.
import type { NoteAddition, WordsEdits } from "../../../contract/generated";
import { Lines, WordsEditor, QUIET, Warnings } from "./card-parts";

function Where({ note }: { note: NoteAddition }) {
  return (
    <Lines
      lines={[
        ["Note", `${note.title} (${note.folder}, ${note.account})`],
        ["On", note.mac],
      ]}
    />
  );
}

/** Where the words go in the note, and who else can see it: what to know before saying yes
 * when others can, or Notes won't say. */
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

/** The words it adds and who else may see them: the heading already names the note (the user,
 * 2026-11-06: said once, and not the Mac it goes through). */
export function NoteShown({ note }: { note: NoteAddition }) {
  return (
    <div className="flex flex-col gap-1">
      <p className="whitespace-pre-wrap">{note.text}</p>
      <Warning note={note} />
    </div>
  );
}

/** The words as the rep edits them; Approve sends them only when changed. */
export function NoteEditor({
  note,
  yes,
  ...decide
}: {
  note: NoteAddition;
  disabled: boolean;
  yes: string;
  onYes: (edits: WordsEdits) => void;
  onCancel: () => void;
}) {
  return (
    <WordsEditor
      label="Words to add"
      action={yes}
      words={note.text}
      rows={6}
      where={<Where note={note} />}
      after={<Warning note={note} />}
      {...decide}
    />
  );
}
