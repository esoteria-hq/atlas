// Pieces every card's body uses: labelled lines, what to know before saying yes (in the warning
// colour), a quiet line, a labelled text field for the editor, and the
// editor of a card whose words are all the rep may change (a note's addition, a text); those of a
// card that runs an app's action: what it runs on, and what the app answered; and a tool's write,
// line by line as the engine drew it from its call.
import { useDraftFields } from "../../store/card-drafts";
import { type ReactNode, use, useEffect } from "react";
import { createPortal } from "react-dom";
import type { ActionArgument, ToolAction, WordsEdits } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { CardDetails, CardFold, CardMainKey } from "../../components/card-frame";

/** Labelled lines, leaving out the empty ones. With `atFold`, only the lines it names stay in
 * sight (the ones that decide the yes: who it reaches, when, how much; REDESIGN-R5 P4); the rest
 * fold under the card's Details, closed at rest, which opens over the card's keys. */
export function Lines({
  lines,
  marked = [],
  atFold,
  alsoFolded = [],
}: {
  lines: [string, ReactNode][];
  /** The labels of lines this revision changed, marked (`Changed`). A marked line is always in
   * sight, whatever `atFold` says: a change is never approved unseen (R38). */
  marked?: readonly string[];
  /** The labels that stay in sight; the others fold. Absent: nothing folds. */
  atFold?: readonly string[];
  /** Lines drawn under Details only, besides what folds (a long note's whole words, its first
   * line in sight). */
  alsoFolded?: [string, ReactNode][];
}) {
  const filled = lines.filter(([, value]) => value);
  const keep = (label: string) => !atFold || atFold.includes(label) || marked.includes(label);
  const above = filled.filter(([label]) => keep(label));
  const below = [
    ...filled.filter(([label]) => !keep(label)),
    ...alsoFolded.filter(([, value]) => value),
  ];
  const fold = use(CardFold);
  const folds = below.length > 0;
  const add = fold?.add;
  const panel = fold?.panel ?? null;
  useEffect(() => (folds && panel && add ? add() : undefined), [folds, panel, add]);
  return (
    <>
      {above.length > 0 && <LineList lines={above} marked={marked} />}
      {folds &&
        (panel ? (
          // Drawn into the foot's panel, which stays hidden until Details opens it.
          createPortal(<LineList lines={below} marked={marked} />, panel)
        ) : (
          // No foot to fold into (a settled card read back): Details in place.
          <CardDetails>
            <LineList lines={below} marked={marked} />
          </CardDetails>
        ))}
    </>
  );
}

function LineList({ lines, marked }: { lines: [string, ReactNode][]; marked: readonly string[] }) {
  return (
    // One label column as wide as the card's longest label, so every line starts at one place.
    <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-2.5 gap-y-0.5 text-meta leading-[18px]">
      {lines.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-ink-3">{label}</dt>{" "}
          <dd data-field={label} className="m-0 min-w-0 text-ink-2 [overflow-wrap:anywhere]">
            {marked.includes(label) ? <Changed>{value}</Changed> : value}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** What this revision of a card changed, marked (Grok Bot's "Changed in this revision"). */
export function Changed({ children, block = false }: { children: ReactNode; block?: boolean }) {
  return (
    <mark className={`rounded-[4px] bg-paper-3 text-ink ${block ? "block" : "px-0.5"}`}>
      {children}
    </mark>
  );
}

// Each field a revision may change, as its card labels it (the engine's `changed_in_revision`).
const REVISED: Record<string, string> = {
  to: "To",
  cc: "Cc",
  bcc: "Bcc",
  subject: "Subject",
  body: "Body",
  text: "Message",
  title: "Title",
  start: "When",
  end: "When",
  location: "Where",
  description: "Notes",
  attendees: "Guests",
  attachments: "Attached",
  files: "Files",
};

/** The labels of the fields `changed` names, once each, in the card's order. */
export function revisedLabels(changed: readonly string[] | undefined): string[] {
  return [...new Set((changed ?? []).map((field) => REVISED[field] ?? field))];
}

/** "Changed in this revision: Subject, Body", on a card Atlas redrafted or changed in words. */
export function ChangedInRevision({ changed }: { changed: readonly string[] | undefined }) {
  const labels = revisedLabels(changed);
  if (labels.length === 0) return null;
  return <p className={QUIET}>Changed in this revision: {labels.join(", ")}</p>;
}

/** A quiet line under a card's facts. */
export const QUIET = "m-0 text-meta text-ink-3";

/** An editor's field: a select or a number as every text field is. */
export const FIELD =
  "h-8 rounded-[10px] bg-paper-2 px-2.5 text-body shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]";

/** What to know before saying yes, above the keys: grey with an info mark, never red (the user,
 * 2026-11-06); nothing when none. */
export function Warnings({ warnings }: { warnings: readonly string[] }) {
  if (warnings.length === 0) return null;
  return (
    <ul
      aria-label="Before you say yes"
      className="m-0 mt-1 flex list-none flex-col gap-1 p-0 text-meta text-ink-3"
    >
      {warnings.map((warning) => (
        <li key={warning} className="flex items-start gap-1.5">
          <Icon name="info" size="s" className="mt-0.5 flex-none" />
          <span>{warning}</span>
        </li>
      ))}
    </ul>
  );
}

/** Each argument an app's action runs with, by its name; nothing when it has none. */
export function RunsOn({ runsOn }: { runsOn: ActionArgument[] }) {
  if (runsOn.length === 0) return null;
  return (
    <section aria-label="Runs on">
      <Lines lines={runsOn.map(({ name, value }) => [name, value])} />
    </section>
  );
}

/** A tool's write, each line as the engine drew it from the call: what it sets, from what it
 * holds now where it changes something. Words keep their line breaks. */
export function ToolActionShown({ action }: { action: ToolAction }) {
  return (
    <section aria-label={`In ${action.app}`} className="mt-1">
      <Lines
        lines={action.lines.map(({ label, value, before }): [string, ReactNode] => [
          label,
          <span key={label} className="whitespace-pre-wrap">
            {before && (
              <>
                <span className="text-ink-3">{before}</span> →{" "}
              </>
            )}
            {value}
          </span>,
        ])}
      />
    </section>
  );
}

/** What an app answered to its action, as words or JSON, scrolling when long. */
export function CameBack({ answer }: { answer: string }) {
  return (
    <pre
      aria-label="What came back"
      className="mt-1 max-h-48 overflow-auto rounded-inset bg-paper p-2.5 font-mono text-faint whitespace-pre-wrap break-all text-ink-2"
    >
      {answer}
    </pre>
  );
}

export function Field({
  label,
  value,
  type = "text",
  onChange,
}: {
  label: string;
  value: string;
  type?: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="grid grid-cols-[4rem_1fr] items-center gap-2">
      <span className="text-meta text-ink-3">{label}</span>
      <input
        aria-label={label}
        type={type}
        className={FIELD}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

/** The words as the rep edits them, under what the card shows of where they go (`where`) and
 * above `after`; Approve sends them only when changed, and only with words unless `mayBeEmpty`
 * (a text whose files still go). */
export function WordsEditor({
  label,
  action,
  words,
  rows,
  where,
  after,
  mayBeEmpty = false,
  disabled,
  onYes,
  onCancel,
}: {
  label: string;
  /** The card's yes word, on the editor's yes. */
  action: string;
  words: string;
  rows: number;
  where: ReactNode;
  after?: ReactNode;
  mayBeEmpty?: boolean;
  disabled: boolean;
  onYes: (edits: WordsEdits) => void;
  onCancel: () => void;
}) {
  const [text, setText] = useDraftFields(words);
  return (
    <div className="flex flex-col gap-2">
      {where}
      <Textarea
        aria-label={label}
        rows={rows}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      {after}
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <CardMainKey
          disabled={disabled || (!mayBeEmpty && !text.trim())}
          onClick={() => onYes(text === words ? {} : { text })}
        >
          {action}
        </CardMainKey>
      </div>
    </div>
  );
}
