// The memory files Atlas reads at the start of every session, and what it learned lately (old
// Atlas apps/desktop/src/renderer/views/atlas/MemoryScreen.tsx `MemoryDetails`, MemoryLineEditor.tsx
// `MemoryFileEdit`; old Atlas ADR-1835, ADR-1942): About you, Context and Preferences,
// each line with where it came from, Edit, Remove (struck where it stood, with Undo) and Forget
// (everywhere, keeping a "don't relearn" marker), and a line
// added; and Recently learned, each line with the user's own words it came from, what Atlas read
// and when, Forget everywhere even after it leaves active memory, and Remove while still kept;
// then Heard, not yet
// kept: what Atlas heard about the user in someone else's message, each with who said it, Keep
// and Dismiss.
import { useQueryClient } from "@tanstack/react-query";
import { type ReactElement, useEffect, useRef, useState } from "react";
import {
  type HeardLine,
  type LearnedLine,
  MEMORY_KEY,
  type MemoryFiles,
  type MemoryLine,
} from "../../api/memory";
import { useSources } from "../../api/sources";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { deviceWord } from "../../lib/platform";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { ForgetLine } from "./ForgetLine";
import { AddLine, LineEditor } from "./MemoryEditors";
import {
  Cite,
  EMPTY,
  LINE,
  LINES,
  OFF,
  SECOND,
  SectionHead,
  StruckLine,
  THIRD,
  useKeptWords,
} from "./memory-parts";
import { citeOf, heardCite, learnedCite, sameLine } from "./memory-words";
import { busyKey, type FileChanges, type Gone } from "./use-file-changes";

/** About you, Context or Preferences: what each says, and how a line is added. */
const FILES = {
  about: {
    title: "About you",
    aside: undefined,
    empty:
      "Atlas doesn't know anything about you yet. Tell it something below; it reads these lines at the start of every session.",
    label: "Remember something",
    key: "Remember",
    placeholder: "Tell Atlas something to remember, like “never email before 8 am”",
    max: undefined,
    done: "Remembered. Atlas reads it at the start of every session.",
  },
  context: {
    title: "Context",
    aside: "What you care about, what you're working on, what to avoid",
    empty:
      "Nothing yet. When you tell Atlas what you're working on or what to steer clear of, it keeps it here.",
    label: "Tell Atlas what you're working on",
    key: "Keep it",
    placeholder: "Tell Atlas what you're working on, like “closing Acme before the quarter ends”",
    max: 400,
    done: "Kept. Atlas reads it at the start of every session.",
  },
  preferences: {
    title: "Preferences",
    aside: "Atlas reads these at the start of every session",
    empty:
      "Nothing yet. When you tell Atlas how you like things done (“keep replies short”), it keeps it here and follows it every time.",
    label: "Tell Atlas how you like things done",
    key: "Keep it",
    placeholder: "Tell Atlas how you like things done, like “always offer two times for a call”",
    max: 400,
    done: "Kept. Atlas reads it at the start of every session.",
  },
} as const;

/** A line forgotten on this visit, where it stood, with its Undo. */
function GoneLine({ gone, where, changes }: { gone: Gone; where: string; changes: FileChanges }) {
  return (
    <StruckLine
      text={gone.shown}
      busy={changes.busy === busyKey.undo(gone.file, gone.text)}
      onUndo={() => void changes.undo(gone, where)}
    />
  );
}

/** About you, Context or Preferences. */
export function LinesSection({
  file,
  lines,
  full,
  now,
  changes,
  onAsk,
}: {
  file: "about" | "context" | "preferences";
  lines: readonly MemoryLine[];
  /** About you is nearly full: how much it holds of how much it can (characters). */
  full: { used: number; cap: number } | null;
  now: Date;
  changes: FileChanges;
  onAsk: (question: string) => boolean;
}) {
  const words = FILES[file];
  const [adding, setAdding] = useKeptWords(`${file}-add`);
  const rows: ReactElement[] = lines.map((line, at) => {
    const gone = changes.gone.find((g) => g.file === file && g.text === line.text);
    return gone ? (
      <GoneLine key={`gone:${line.text}`} gone={gone} where={words.title} changes={changes} />
    ) : (
      <KeptLine key={line.text} file={file} line={line} at={at} now={now} changes={changes} />
    );
  });
  // A line forgotten on this visit stays where it stood, struck, with its Undo.
  for (const gone of [...changes.gone].sort((a, b) => a.at - b.at)) {
    if (gone.file === file && !lines.some((line) => line.text === gone.text))
      rows.splice(
        gone.at,
        0,
        <GoneLine key={`gone:${gone.text}`} gone={gone} where={words.title} changes={changes} />,
      );
  }
  const add = () => {
    if (lines.some((line) => sameLine(line.text, adding) || sameLine(line.shown, adding))) {
      setAdding("");
      toast("Atlas already remembers that.");
      return;
    }
    void changes.add(file, adding, words.done).then((done) => done && setAdding(""));
  };
  return (
    <>
      <SectionHead title={words.title}>{words.aside}</SectionHead>
      {rows.length ? <ol className={LINES}>{rows}</ol> : <p className={EMPTY}>{words.empty}</p>}
      {full && full.cap > 0 && full.used >= full.cap * 0.9 && (
        <p className="m-0 text-faint text-ink-3">
          Memory is nearly full: {full.used.toLocaleString("en-US")} of{" "}
          {full.cap.toLocaleString("en-US")} characters. Remove a line to make room.
        </p>
      )}
      <AddLine
        value={adding}
        onValue={setAdding}
        maxLength={words.max}
        placeholder={words.placeholder}
        label={words.label}
        keyLabel={words.key}
        busy={changes.busy === busyKey.add(file)}
        onAsk={onAsk}
        onAdd={add}
      />
    </>
  );
}

/** A line Atlas keeps: its words, where they came from, Edit in place, Remove and Forget. */
function KeptLine({
  file,
  line,
  at,
  now,
  changes,
}: {
  file: "about" | "context" | "preferences";
  line: MemoryLine;
  /** Where it stands in its file. */
  at: number;
  now: Date;
  changes: FileChanges;
}) {
  const offline = useOffline();
  const cite = citeOf(line.source, line.at, now, deviceWord());
  return (
    <li className={LINE}>
      <span className="col-start-1">{line.shown}</span>
      {cite && <Cite>{cite}</Cite>}
      <LineEdit file={file} line={line} />
      <div className={cn(THIRD, "flex gap-1")}>
        <Button
          variant="ghost"
          size="sm"
          aria-label={`Remove: ${line.shown}`}
          title={offline ? OFF : undefined}
          disabled={offline || changes.busy === busyKey.remove(file, line.text)}
          onClick={() => void changes.remove(file, line, at)}
        >
          Remove
        </Button>
        <ForgetLine line={line} disabled={offline} />
      </div>
    </li>
  );
}

/** Edit, then the line's words as shown in a box under it, saved where Atlas keeps them (the
 * engine reads them in the voice the line was shown in). */
function LineEdit({
  file,
  line: { text, shown },
}: {
  file: "about" | "context" | "preferences";
  line: MemoryLine;
}) {
  const sources = useSources();
  const queries = useQueryClient();
  const offline = useOffline();
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const save = async () => {
    if (!draft?.trim() || offline) return;
    setBusy(true);
    setError("");
    const failed = () => {
      setError("This line couldn't be updated. Your words are still here. Refresh and try again.");
      setBusy(false);
    };
    const fixed = await attempt(sources.fixLine(file, text, draft.trim()));
    if (!fixed.ok) return failed();
    setDraft(null);
    const reread = await attempt(queries.invalidateQueries({ queryKey: MEMORY_KEY }));
    if (!reread.ok) return failed();
    setBusy(false);
  };
  if (draft === null) {
    return (
      <Button
        variant="ghost"
        size="sm"
        disabled={offline}
        aria-label={`Edit: ${shown}`}
        onClick={() => setDraft(shown)}
        className={SECOND}
      >
        Edit
      </Button>
    );
  }
  return (
    <div className="col-span-full row-start-3 mt-2">
      <LineEditor
        label="memory"
        text={draft}
        onText={setDraft}
        busy={busy}
        onSave={() => void save()}
        onCancel={() => {
          setDraft(null);
          setError("");
        }}
      />
      {error && (
        <p role="alert" className="m-0 mt-2 text-meta">
          {error}
        </p>
      )}
    </div>
  );
}

/** Recently learned, and what Atlas heard but didn't keep. `lit` (this week's, after See them)
 * wash once, and the first takes focus. */
export function LearnedSection({
  learned,
  now,
  lit,
  changes,
}: {
  learned: NonNullable<MemoryFiles["learned"]>;
  now: Date;
  lit: ReadonlySet<string>;
  changes: FileChanges;
}) {
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    const first = lit.size ? list.current?.querySelector("[data-lit]") : null;
    if (first instanceof HTMLElement) first.focus();
  }, [lit]);
  return (
    <>
      <SectionHead title="Recently learned" />
      {learned.lines.length ? (
        <ol ref={list} className={LINES}>
          {learned.lines.map((line, at) => {
            const gone =
              line.file && changes.gone.find((g) => g.file === line.file && g.text === line.text);
            return gone ? (
              <GoneLine key={line.key} gone={gone} where="Memory" changes={changes} />
            ) : (
              <LearnedRow
                key={line.key}
                line={line}
                at={at}
                now={now}
                lit={lit.has(line.key)}
                changes={changes}
              />
            );
          })}
        </ol>
      ) : (
        <p className={EMPTY}>
          Nothing learned yet. What Atlas reads in your mail, your meetings and your asks lands
          here, with where it read it.
        </p>
      )}
      {learned.heard.length > 0 && (
        <>
          <SectionHead title="Heard, not yet kept" />
          <p className="m-0 mb-2 text-meta text-ink-3">
            Atlas read these, but you didn't tell it. It doesn't use them until you keep them.
          </p>
          <ol className={LINES} aria-label="Heard, not yet kept">
            {learned.heard.map((heard) => (
              <HeardRow key={heard.key} line={heard} now={now} changes={changes} />
            ))}
          </ol>
        </>
      )}
    </>
  );
}

function HeardRow({ line, now, changes }: { line: HeardLine; now: Date; changes: FileChanges }) {
  const offline = useOffline();
  const busy = changes.busy === busyKey.heard(line.key);
  return (
    <li className={cn(LINE, "grid-cols-[minmax(0,1fr)_auto]")}>
      <span className="col-start-1">{line.shown}</span>
      {line.said && (
        <span className="col-start-1 line-clamp-2 text-meta text-ink-2">“{line.said}”</span>
      )}
      <Cite>{heardCite(line, now, deviceWord())}</Cite>
      <span className="col-start-2 row-span-3 row-start-1 flex items-start gap-1.5">
        <Button
          variant="quiet"
          size="sm"
          disabled={busy || offline}
          title={offline ? OFF : undefined}
          aria-label={`Keep: ${line.shown}`}
          onClick={() => void changes.keepHeard(line.key, line.shown)}
        >
          Keep
        </Button>
        <Button
          variant="ghost"
          size="sm"
          disabled={busy || offline}
          title={offline ? OFF : undefined}
          aria-label={`Dismiss: ${line.shown}`}
          onClick={() => void changes.dismissHeard(line.key, line.shown)}
        >
          Dismiss
        </Button>
      </span>
    </li>
  );
}

function LearnedRow({
  line,
  at,
  now,
  lit,
  changes,
}: {
  line: LearnedLine;
  at: number;
  now: Date;
  lit: boolean;
  changes: FileChanges;
}) {
  const offline = useOffline();
  const file = line.file;
  return (
    <li
      tabIndex={-1}
      data-lit={lit || undefined}
      className={cn(
        LINE,
        "grid-cols-[minmax(0,1fr)_auto]",
        lit && "animate-wash motion-reduce:animate-none",
      )}
    >
      <span className="col-start-1">{line.shown}</span>
      {line.said && <span className="col-start-1 text-meta text-ink-2">“{line.said}”</span>}
      <Cite>{learnedCite(line, now, deviceWord())}</Cite>
      <div
        className={cn(
          "col-start-2 row-start-1 flex items-start gap-1",
          line.said ? "row-span-3" : "row-span-2",
        )}
      >
        {file && (
          <Button
            variant="ghost"
            size="sm"
            aria-label={`Remove: ${line.shown}`}
            title={offline ? OFF : undefined}
            disabled={offline || changes.busy === busyKey.remove(file, line.text)}
            onClick={() => void changes.remove(file, line, at)}
          >
            Remove
          </Button>
        )}
        <ForgetLine line={line} disabled={offline} />
      </div>
    </li>
  );
}
