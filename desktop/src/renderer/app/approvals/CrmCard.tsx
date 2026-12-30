// A CRM card's body: each field as the CRM holds it now beside what it would become, and a note.
// While it waits the new values are changed where they stand, a deal's stage by walking it along
// its own pipeline.
import { type ReactNode, useState } from "react";
import type { CrmChange, CrmEdits, CrmFieldChange } from "../../../contract/generated";
import { DateField } from "../../components/ui/date-field";
import { valueWords } from "../../lib/field-words";
import { cn } from "../../lib/utils";
import { useDraftFields } from "../../store/card-drafts";
import { StageTrack } from "./card-meters";
import { LineInput, WordsLine } from "./edit-line";
import { type InPlaceProps, sendsOnModEnter, useReport } from "./in-place";

const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** Now beside after, a line for each field: `after` draws the new value, `under` what stands below
 * that line. */
function Fields({
  change,
  after,
  under,
  note,
}: {
  change: CrmChange;
  after: (each: CrmFieldChange) => ReactNode;
  under: (each: CrmFieldChange) => ReactNode;
  note?: ReactNode;
}) {
  return (
    <dl className="m-0 grid grid-cols-[auto_auto_auto_1fr] items-baseline gap-x-3 gap-y-1.5 text-meta leading-[1.45] @max-[400px]/card:grid-cols-[auto_1fr]">
      {change.changes.map((each) => (
        <div key={each.field} className="contents">
          <dt className="text-ink-3">{each.label}</dt>{" "}
          <dd data-field={each.label} className="contents">
            <span className="min-w-0 text-ink-3 [overflow-wrap:anywhere]">
              {each.old ? valueWords(each.old) : "empty"}
            </span>{" "}
            <span className="self-center text-ink-3 @max-[400px]/card:hidden">→</span>{" "}
            <span className="min-w-0 font-medium text-ink [overflow-wrap:anywhere] @max-[400px]/card:col-start-2">
              {after(each)}
            </span>
          </dd>
          {under(each)}
        </div>
      ))}
      {note && (
        <div className="contents">
          <dt className="text-ink-3">Note</dt>{" "}
          <dd data-field="Note" className="col-[2/-1] m-0 min-w-0 text-ink-2">
            {note}
          </dd>
        </div>
      )}
    </dl>
  );
}

export function CrmShown({ change }: { change: CrmChange }) {
  return (
    <div className="flex flex-col gap-2.5">
      <Fields
        change={change}
        after={(each) => valueWords(each.new)}
        under={(each) =>
          each.field === "stage" && (
            <div className="col-span-full py-1 empty:hidden">
              <StageTrack stages={change.stages} from={each.old} to={each.new} />
            </div>
          )
        }
        note={change.note && <NoteWords words={change.note} />}
      />
    </div>
  );
}

/** The new values as the user changes them; its yes sends only the ones they changed. */
export function CrmInPlace({
  change,
  report,
  onSend,
  marked,
}: InPlaceProps & { change: CrmChange }) {
  const proposed: Record<string, string> = {
    ...Object.fromEntries(change.changes.map((each) => [each.field, each.new])),
    ...(change.note === null ? {} : { note: change.note }),
  };
  const names = {
    ...Object.fromEntries(change.changes.map((each) => [each.field, each.label])),
    note: "Note",
  };
  const [draft, setDraft] = useDraftFields(proposed, { names });
  const edits: CrmEdits = Object.fromEntries(
    Object.entries(draft).filter(([field, value]) => value !== proposed[field]),
  );
  // Put back to what the CRM holds everywhere, there is nothing left to say yes to.
  const ready =
    Object.values(draft).every((value) => value.trim() !== "") &&
    (change.note !== null ||
      change.changes.length === 0 ||
      change.changes.some((each) => draft[each.field] !== each.old));
  useReport({ edits, ready }, report);
  const set = (field: string, value: string) => setDraft((now) => ({ ...now, [field]: value }));
  const [over, setOver] = useState<string | null>(null);
  const after = ({ field, label }: CrmFieldChange) => {
    const value = draft[field] ?? "";
    if (field === "stage")
      return change.stages.includes(value) ? (
        <span className={cn(over && over !== value && "text-ink-3")}>{over ?? value}</span>
      ) : (
        <Changeable label={label} value={value} onChange={(next) => set(field, next)} />
      );
    if (field === "close_date" && DAY.test(value))
      return (
        <DateField
          aria-label={label}
          value={value}
          onChange={(day) => set(field, day)}
          className="-mx-1.5 -my-0.5 inline-flex h-6 rounded-[6px] bg-transparent px-1.5 text-meta font-medium shadow-none transition-colors hover:bg-paper [&>svg]:size-3"
        />
      );
    return <Changeable label={label} value={value} onChange={(next) => set(field, next)} />;
  };
  return (
    <div className="flex flex-col gap-2.5" onKeyDown={sendsOnModEnter(onSend)}>
      <Fields
        change={change}
        after={after}
        under={(each) =>
          each.field === "stage" && (
            <div className="col-span-full empty:hidden">
              <StageTrack
                stages={change.stages}
                from={each.old}
                to={draft.stage ?? each.new}
                onPick={(stage) => set("stage", stage)}
                under={over}
                onOver={setOver}
              />
            </div>
          )
        }
        note={
          change.note !== null && (
            <WordsLine
              label="Note"
              words={draft.note ?? ""}
              changed={marked.includes("Note")}
              onChange={(note) => set("note", note)}
            >
              <NoteWords words={draft.note ?? ""} />
            </WordsLine>
          )
        }
      />
    </div>
  );
}

function Changeable(props: { label: string; value: string; onChange: (value: string) => void }) {
  return <LineInput {...props} className="font-medium" />;
}

const NoteWords = ({ words }: { words: string }) => (
  <span className="whitespace-pre-wrap [overflow-wrap:anywhere]">{words}</span>
);
