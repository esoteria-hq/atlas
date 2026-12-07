// Pieces every card's body uses: labelled lines, warnings, a quiet line, fields and editors.
import { useDraftFields } from "../../store/card-drafts";
import { type ReactNode, use, useEffect } from "react";
import { createPortal } from "react-dom";
import type { ActionArgument, ToolAction, WordsEdits } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { CardDetails, CardFold, CardMainKey } from "../../components/card-frame";

/** Labelled lines, leaving out empty ones; with `atFold`, only the lines it names stay in sight. */
export function Lines({
  lines,
  marked = [],
  atFold,
  alsoFolded = [],
}: {
  lines: [string, ReactNode][];
  /** Labels this revision changed, marked; a marked line stays in sight whatever `atFold` says. */
  marked?: readonly string[];
  /** The labels that stay in sight; the others fold. Absent: nothing folds. */
  atFold?: readonly string[];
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
          createPortal(<LineList lines={below} marked={marked} />, panel)
        ) : (
          <CardDetails>
            <LineList lines={below} marked={marked} />
          </CardDetails>
        ))}
    </>
  );
}

function LineList({ lines, marked }: { lines: [string, ReactNode][]; marked: readonly string[] }) {
  return (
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

export function Changed({ children, block = false }: { children: ReactNode; block?: boolean }) {
  return (
    <mark className={`rounded-[4px] bg-paper-3 text-ink ${block ? "block" : "px-0.5"}`}>
      {children}
    </mark>
  );
}

const FIELD_LABELS: Record<string, string> = {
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

/** A card field's name as the card shows it. */
export const fieldLabel = (field: string): string => FIELD_LABELS[field] ?? field;

export function revisedLabels(changed: readonly string[] | undefined): string[] {
  return [...new Set((changed ?? []).map(fieldLabel))];
}

export function ChangedInRevision({ changed }: { changed: readonly string[] | undefined }) {
  const labels = revisedLabels(changed);
  if (labels.length === 0) return null;
  return <p className={QUIET}>Changed in this revision: {labels.join(", ")}</p>;
}

export const QUIET = "m-0 text-meta text-ink-3";

export const FIELD =
  "h-8 rounded-[10px] bg-paper-2 px-2.5 text-body shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]";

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

export function RunsOn({ runsOn }: { runsOn: ActionArgument[] }) {
  if (runsOn.length === 0) return null;
  return (
    <section aria-label="Runs on">
      <Lines lines={runsOn.map(({ name, value }) => [name, value])} />
    </section>
  );
}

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

/** Approve sends the words only when changed, and never empty unless `mayBeEmpty`. */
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
  const [text, setText] = useDraftFields(words, { names: { text: label } });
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
