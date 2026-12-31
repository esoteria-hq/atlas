// Pieces card bodies share: labelled lines, warnings, a quiet line, tool actions, and outcomes.
import { type ReactNode, use, useEffect } from "react";
import { createPortal } from "react-dom";
import type { ActionArgument, ToolAction } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { fieldWords, pointsInside, valueWords } from "../../lib/field-words";
import { cn } from "../../lib/utils";
import { CardDetails, CardFold } from "../../components/card-frame";
import { CommandBlock } from "./command-text";

/** Labelled lines, leaving out empty ones; with `atFold`, only the lines it names stay in sight. */
export function Lines({
  lines,
  marked = [],
  atFold,
  alsoFolded = [],
  divided = false,
}: {
  lines: [string, ReactNode][];
  /** Labels this revision changed, marked; a marked line stays in sight whatever `atFold` says. */
  marked?: readonly string[];
  /** The labels that stay in sight; the others fold. Absent: nothing folds. */
  atFold?: readonly string[];
  alsoFolded?: [string, ReactNode][];
  /** A little more room under the lines, when the words themselves follow. */
  divided?: boolean;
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
      {above.length > 0 && <LineList lines={above} marked={marked} divided={divided} />}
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

/** A few words each, so the facts stand side by side, each under its label. */
const SHORT = 26;
const isShort = (value: ReactNode) => typeof value === "string" && value.length <= SHORT;

function LineList({
  lines,
  marked,
  divided = false,
}: {
  lines: [string, ReactNode][];
  marked: readonly string[];
  divided?: boolean;
}) {
  if (marked.length === 0 && lines.length > 1 && lines.every(([, value]) => isShort(value)))
    return (
      <dl
        className={cn(
          "m-0 gap-x-7 gap-y-2 py-0.5 text-meta leading-[1.45]",
          lines.length > 3 ? "grid grid-cols-2 @min-[680px]/card:grid-cols-4" : "flex flex-wrap",
        )}
      >
        {lines.map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className="text-faint text-ink-3">{label}</dt>{" "}
            <dd data-field={label} className="m-0 text-ink [overflow-wrap:anywhere]">
              {value}
            </dd>
          </div>
        ))}
      </dl>
    );
  return (
    <dl
      className={`m-0 grid grid-cols-[auto_1fr] items-baseline gap-x-3 gap-y-1 text-meta leading-[1.45]${divided ? " pb-0.5" : ""}`}
    >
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
  from_address: "From",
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

/** What an app's action runs on, in the user's words: what tells them something in sight, and the
 * app's own references under Details. */
export function runsOnLines(runsOn: ActionArgument[]): {
  shown: [string, string][];
  inside: [string, string][];
} {
  const labels = runsOn.map(({ name }) => fieldWords(name));
  const lines = runsOn.map(({ name, value }, at) => ({
    name,
    // Two fields that would read the same ("name", "full_name") keep names that differ.
    line: [
      labels.indexOf(labels[at] ?? "") === at ? (labels[at] ?? name) : name.replace(/[_-]+/g, " "),
      valueWords(value),
    ] as [string, string],
  }));
  return {
    shown: lines.flatMap(({ name, line }) => (pointsInside(name) ? [] : [line])),
    inside: lines.flatMap(({ name, line }) => (pointsInside(name) ? [line] : [])),
  };
}

/** The engine words most of an action's labels itself; one that is still a program's name isn't. */
const labelWords = (label: string) =>
  /_|[a-z][A-Z]/.test(label) || pointsInside(label) ? fieldWords(label) : label;

/** All a tool's call would do is in sight, since that is what the yes is given to: only what the
 * card's title says already and the app's own references fold. */
export function ToolActionShown({ action, title }: { action: ToolAction; title: string }) {
  const lines = action.lines.map(({ label, value, before }) => ({
    folds: pointsInside(label) || (!before && !!value && title.includes(value)),
    line: [
      labelWords(label),
      label === "Command" && !before ? (
        <CommandBlock key={label} command={value} />
      ) : !before && !value.includes("\n") ? (
        valueWords(value)
      ) : (
        <span key={label} className="whitespace-pre-wrap">
          {before && (
            <>
              <s className="text-ink-3">{valueWords(before)}</s> →{" "}
            </>
          )}
          {valueWords(value)}
        </span>
      ),
    ] as [string, ReactNode],
  }));
  return (
    <section aria-label={`In ${action.app}`}>
      <Lines
        lines={lines.filter(({ folds }) => !folds).map(({ line }) => line)}
        alsoFolded={lines.filter(({ folds }) => folds).map(({ line }) => line)}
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
