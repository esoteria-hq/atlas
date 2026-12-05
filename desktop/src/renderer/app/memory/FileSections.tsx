// Three of the memory files (old Atlas apps/desktop/src/renderer/views/atlas/MemoryScreen.tsx
// `MemoryDetails`; old Atlas ADR-1835): Facts, each line with where Atlas read it, Correct
// (the right version, kept through every rewrite), Remove (Undo in the toast) and Forget (everywhere,
// keeping a "don't relearn" marker), a line added, and
// what was dropped and why (with Undo on a line moved to Archived memory); How you sell, field by
// field, each edited in place; and Your voice, each line taken off ("Not me") or said the user's
// way, with what Atlas learned from their edits and what they said themselves. A correction keeps its words when its line changed meanwhile.
import { type FormEvent, type KeyboardEvent, type ReactNode, useRef, useState } from "react";
import { isRecord, readJson } from "../../../shared/narrow";
import type { MemoryFiles, MemoryLine, ShownLine } from "../../api/memory";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { deviceWord } from "../../lib/platform";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { ForgetLine } from "./ForgetLine";
import { AddLine } from "./MemoryEditors";
import {
  Cite,
  EMPTY,
  LINE,
  LINES,
  OFF,
  SECOND,
  SectionHead,
  THIRD,
  useKeptWords,
} from "./memory-parts";
import {
  citeOf,
  dateWords,
  droppedWhy,
  rewriteWords,
  sameLine,
  SELLING_LABEL,
  SELLING_MAX,
} from "./memory-words";
import { busyKey, type FileChanges } from "./use-file-changes";

/** A line put right in place: its old words struck over a box for the right ones. */
function FixRow({
  shown,
  label,
  placeholder,
  text,
  onText,
  maxLength,
  busy,
  onSave,
  onCancel,
}: {
  shown: string;
  label: string;
  placeholder: string;
  text: string;
  onText: (text: string) => void;
  maxLength?: number;
  busy: boolean;
  onSave: () => void;
  onCancel: () => void;
}) {
  const offline = useOffline();
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (text.trim()) onSave();
  };
  return (
    <li className={cn(LINE, "grid-cols-[minmax(0,1fr)_auto]")}>
      <span className="col-span-full text-ink-3">
        <s>{shown}</s>
      </span>
      <form
        autoComplete="off"
        onSubmit={save}
        className="flex min-h-10 items-center gap-1.5 rounded-[10px] bg-paper-2 py-1 pr-1 pl-3 shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
      >
        <input
          autoFocus
          value={text}
          maxLength={maxLength}
          placeholder={placeholder}
          aria-label={label}
          onChange={(event) => onText(event.target.value)}
          className="min-w-0 flex-1 bg-transparent text-body outline-none placeholder:text-ink-3"
        />
        <Button
          type="submit"
          variant="ghost"
          size="icon-sm"
          aria-label="Save"
          title={offline ? OFF : "Save"}
          disabled={busy}
        >
          <Icon name="check" size="s" />
        </Button>
      </form>
      <Button variant="ghost" size="sm" onClick={onCancel}>
        Cancel
      </Button>
    </li>
  );
}

/** The correction being written, kept while the rep goes elsewhere: the line and the right words. */
function useCorrection(): [
  { line: string; text: string } | null,
  (fix: { line: string; text: string } | null) => void,
] {
  const [kept, setKept] = useKeptWords("business-fix");
  return [readCorrection(kept), (next) => setKept(next ? JSON.stringify(next) : "")];
}

function readCorrection(kept: string): { line: string; text: string } | null {
  const fix = kept ? readJson(kept) : null;
  return isRecord(fix) && typeof fix.line === "string" && typeof fix.text === "string"
    ? { line: fix.line, text: fix.text }
    : null;
}

/** Facts: what Atlas keeps about the user's work and life, each line shown with where it read it. */
export function BusinessSection({
  business,
  now,
  changes,
  onAsk,
}: {
  business: NonNullable<MemoryFiles["business"]>;
  now: Date;
  changes: FileChanges;
  onAsk: (question: string) => boolean;
}) {
  const [fix, setFix] = useCorrection();
  const [adding, setAdding] = useKeptWords("business-add");
  // The line being corrected changed since it was opened: the words go with the next Correct.
  const fixing = fix && business.lines.find((line) => line.text === fix.line);
  const orphan = !!fix && !fixing;
  const correct = async () => {
    if (!fix) return;
    if (sameLine(fix.text, fix.line) || (fixing && sameLine(fix.text, fixing.shown))) {
      toast("That reads the same as the line. Say what's right instead.");
      return;
    }
    if (await changes.correct(fix.line, fix.text)) setFix(null);
  };
  return (
    <>
      <SectionHead title="Facts">{rewriteWords(business, now) || undefined}</SectionHead>
      {orphan && fix && (
        <p role="status" className={EMPTY}>
          The line you were correcting changed since you opened it. Press Correct on the line that's
          wrong now; your words go with you: “{fix.text}”.
        </p>
      )}
      {business.lines.length ? (
        <ol className={LINES}>
          {business.lines.map((line, i) =>
            fix?.line === line.text ? (
              <FixRow
                key={`fix:${line.text}`}
                shown={line.shown}
                label="The right version"
                placeholder="What's right?"
                text={fix.text}
                onText={(text) => setFix({ line: line.text, text })}
                busy={changes.busy === busyKey.fix("business", line.text)}
                onSave={() => void correct()}
                onCancel={() => setFix(null)}
              />
            ) : (
              <BusinessLine
                key={`${i}:${line.text}`}
                line={line}
                now={now}
                changes={changes}
                onCorrect={() => setFix({ line: line.text, text: orphan && fix ? fix.text : "" })}
              />
            ),
          )}
        </ol>
      ) : (
        <p className={EMPTY}>
          Atlas hasn't kept any facts yet. It keeps what it learns about your work and life as you
          work together, with where each line came from, and you can add a line here.
        </p>
      )}
      <AddLine
        value={adding}
        onValue={setAdding}
        maxLength={600}
        placeholder="Add a fact, like “We ship bulk cargo out of Rotterdam”"
        label="Add a fact"
        keyLabel="Add"
        busy={changes.busy === busyKey.add("business")}
        onAsk={onAsk}
        onAdd={() =>
          void changes
            .add("business", adding, "Added. Atlas keeps it through every rewrite of your facts.")
            .then((done) => done && setAdding(""))
        }
      />
      {business.dropped.length > 0 && (
        <Aside label="Dropped">
          {business.dropped.map((dropped) => (
            <div
              key={`${dropped.at}:${dropped.text}`}
              className="m-0 flex flex-wrap items-center gap-2.5 text-meta"
            >
              <s className="text-ink-2">{dropped.shown}</s>
              <span className="text-faint text-ink-3">{droppedWhy(dropped, now)}</span>
              {dropped.undo && <BringBack line={dropped} undo={dropped.undo} changes={changes} />}
              {dropped.why === "archived" && <ForgetLine line={dropped} />}
            </div>
          ))}
        </Aside>
      )}
    </>
  );
}

/** Undo on a line Atlas moved to Archived memory to make room: it comes back into Facts. */
function BringBack({
  line: { text, shown },
  undo,
  changes,
}: {
  line: ShownLine;
  undo: string;
  changes: FileChanges;
}) {
  const offline = useOffline();
  return (
    <Button
      variant="ghost"
      size="sm"
      aria-label={`Undo: Moved to Archived memory ${shown}`}
      title={offline ? OFF : undefined}
      disabled={offline || changes.busy === busyKey.undo("business", text)}
      onClick={() => void changes.undo({ file: "business", text, shown, at: 0, undo }, "Facts")}
    >
      <Icon name="undo" size="xs" />
      Undo
    </Button>
  );
}

/** A line of Facts: where Atlas read it, Correct, Remove and Forget. */
function BusinessLine({
  line,
  now,
  changes,
  onCorrect,
}: {
  line: MemoryLine;
  now: Date;
  changes: FileChanges;
  onCorrect: () => void;
}) {
  const offline = useOffline();
  const cite = citeOf(line.source, line.at, now, deviceWord());
  return (
    <li className={LINE}>
      <span className="col-start-1">{line.shown}</span>
      {cite && <Cite>{cite}</Cite>}
      <Button
        variant="faint"
        size="icon-sm"
        aria-label={`Correct this line: ${line.shown}`}
        title={offline ? OFF : "Correct this line"}
        disabled={offline}
        onClick={onCorrect}
        className={SECOND}
      >
        <Icon name="pen" size="s" />
      </Button>
      <div className={cn(THIRD, "flex gap-1")}>
        <Button
          variant="ghost"
          size="sm"
          aria-label={`Remove: ${line.shown}`}
          title={offline ? OFF : undefined}
          disabled={offline || changes.busy === busyKey.off("business", line.text)}
          onClick={() =>
            void changes.takeOff(
              "business",
              line,
              "Removed. Atlas leaves it out of every rewrite of your facts.",
              "your facts",
            )
          }
        >
          Remove
        </Button>
        <ForgetLine line={line} disabled={offline} />
      </div>
    </li>
  );
}

/** A quiet part under a section: its label, then its lines. */
export function Aside({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-2 border-t border-hair-2 pt-4">
      <span className="label">{label}</span>
      {children}
    </div>
  );
}

/** How you sell: each answer under its label, edited in place. Every question shows, answered or
 * not. */
export function SellingSection({
  fields,
  changes,
}: {
  fields: NonNullable<MemoryFiles["selling"]>;
  changes: FileChanges;
}) {
  const [editing, setEditing] = useState<{ key: string; value: string } | null>(null);
  const [saved, setSaved] = useState(false);
  const answers = Object.keys(SELLING_LABEL).map(
    (key) => fields.find((field) => field.key === key) ?? { key, shown: "" },
  );
  const save = async () => {
    if (!editing) return;
    if (await changes.saveSelling(editing.key, editing.value)) {
      setEditing(null);
      setSaved(true);
    }
  };
  return (
    <>
      <SectionHead title="How you sell" />
      <dl className="m-0 flex flex-col">
        {answers.map(({ key, shown }) => (
          <SellingAnswer
            key={key}
            label={SELLING_LABEL[key] ?? key}
            value={shown}
            editing={editing?.key === key ? editing.value : null}
            busy={changes.busy === busyKey.sell(key)}
            onEdit={(next) => {
              setEditing(next === null ? null : { key, value: next });
              setSaved(false);
            }}
            onSave={() => void save()}
          />
        ))}
      </dl>
      {saved && (
        <p className="m-0 inline-flex items-center gap-1.5 text-meta">
          <Icon name="check" size="xs" />
          Saved. Atlas reads How you sell before it writes for you.
        </p>
      )}
    </>
  );
}

/** One answer of How you sell: its words, or empty, with Edit; edited, its box. */
function SellingAnswer({
  label,
  value,
  editing,
  busy,
  onEdit,
  onSave,
}: {
  label: string;
  value: string;
  /** The words being edited; null when it isn't. */
  editing: string | null;
  busy: boolean;
  /** New words to edit, or null to stop. */
  onEdit: (value: string | null) => void;
  onSave: () => void;
}) {
  const offline = useOffline();
  return (
    <div className="-mx-2 grid grid-cols-[190px_minmax(0,1fr)] gap-3 rounded-[6px] border-b border-hair-2 px-2 py-2.5 text-body max-[760px]:grid-cols-1 max-[760px]:gap-1">
      <dt className="text-meta text-ink-3">{label}</dt>
      <dd className="m-0 flex flex-wrap items-start gap-2">
        {editing !== null ? (
          <SellEdit
            label={label}
            value={editing}
            busy={busy}
            onChange={onEdit}
            onCancel={() => onEdit(null)}
            onSave={onSave}
          />
        ) : value.trim() ? (
          <span className="min-w-0 flex-1 whitespace-pre-wrap [overflow-wrap:anywhere]">
            {value}
          </span>
        ) : (
          <span className="min-w-0 flex-1 text-faint text-ink-3">
            Empty. Atlas asks the first time it needs it.
          </span>
        )}
        {editing === null && (
          <Button
            variant="faint"
            size="icon-sm"
            aria-label={`Edit ${label}`}
            title={offline ? OFF : `Edit ${label}`}
            disabled={offline}
            onClick={() => onEdit(value)}
          >
            <Icon name="pen" size="s" />
          </Button>
        )}
      </dd>
    </div>
  );
}

/** One answer's words: Escape leaves the box for Cancel, ⌘Enter saves. */
function SellEdit({
  label,
  value,
  busy,
  onChange,
  onCancel,
  onSave,
}: {
  label: string;
  value: string;
  busy: boolean;
  onChange: (value: string) => void;
  onCancel: () => void;
  onSave: () => void;
}) {
  const offline = useOffline();
  const cancel = useRef<HTMLButtonElement>(null);
  const onKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Escape") {
      event.preventDefault();
      cancel.current?.focus();
    } else if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      onSave();
    }
  };
  return (
    <>
      <Textarea
        autoFocus
        value={value}
        maxLength={SELLING_MAX}
        aria-label={`Edit ${label}`}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={onKey}
        size="grows"
        className="basis-full"
      />
      <div className="flex gap-2">
        <Button ref={cancel} variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          keepWidth
          variant="primary"
          size="sm"
          disabled={busy || offline}
          title={offline ? OFF : undefined}
          onClick={onSave}
        >
          {busy ? "Saving…" : "Save"}
        </Button>
      </div>
    </>
  );
}

/** Your voice: how the rep writes, each line taken off or said their way, with Undo. */
export function VoiceSection({
  voice,
  now,
  changes,
}: {
  voice: NonNullable<MemoryFiles["voice"]>;
  now: Date;
  changes: FileChanges;
}) {
  const [fixing, setFixing] = useState<{ line: string; text: string } | null>(null);
  const row = (line: string, when?: string) =>
    fixing?.line === line ? (
      <FixRow
        key={`fix:${line}`}
        shown={line}
        label="How you'd put it"
        placeholder="How you'd put it"
        text={fixing.text}
        onText={(text) => setFixing({ line, text })}
        maxLength={400}
        busy={changes.busy === busyKey.off("voice", line)}
        onSave={() =>
          void changes.sayItYourWay(line, fixing.text).then((done) => done && setFixing(null))
        }
        onCancel={() => setFixing(null)}
      />
    ) : (
      <VoiceLine
        key={line}
        line={line}
        when={when}
        changes={changes}
        onCorrect={() => setFixing({ line, text: "" })}
      />
    );
  return (
    <>
      <SectionHead title="Your voice">
        {voice.readFrom
          ? `Read from ${voice.readFrom.toLocaleString("en-US")} emails you sent${voice.readOn ? `, ${dateWords(voice.readOn, now)}` : ""}`
          : undefined}
      </SectionHead>
      {voice.lines.length ? (
        <ol className={LINES}>{voice.lines.map((line) => row(line))}</ol>
      ) : (
        <p className={EMPTY}>
          Atlas hasn't learned your voice yet. It reads the mail you send once your mailbox is
          connected, then learns from your edits to its drafts.
        </p>
      )}
      {voice.learned.length > 0 && (
        <Aside label="Learned from your edits">
          <ol className={LINES}>
            {voice.learned.map((l) => row(l.line, l.at ? dateWords(l.at, now) : undefined))}
          </ol>
        </Aside>
      )}
      {voice.said.length > 0 && (
        <Aside label="You said">
          {voice.said.map((line) => (
            <p key={line} className="m-0 text-meta">
              {line}
            </p>
          ))}
        </Aside>
      )}
    </>
  );
}

function VoiceLine({
  line,
  when,
  changes,
  onCorrect,
}: {
  line: string;
  when?: string;
  changes: FileChanges;
  onCorrect: () => void;
}) {
  const offline = useOffline();
  return (
    <li className={LINE}>
      <span className="col-start-1">{line}</span>
      {when && <Cite>{when}</Cite>}
      <Button
        variant="faint"
        size="icon-sm"
        aria-label={`Correct: ${line}`}
        title={offline ? OFF : "Correct: say it your way"}
        disabled={offline}
        onClick={onCorrect}
        className={SECOND}
      >
        <Icon name="pen" size="s" />
      </Button>
      <Button
        variant="ghost"
        size="sm"
        aria-label={`Not me: ${line}`}
        title={offline ? OFF : undefined}
        disabled={offline || changes.busy === busyKey.off("voice", line)}
        onClick={() =>
          void changes.takeOff(
            "voice",
            { text: line, shown: line },
            "Taken off. Atlas won't write that way for you.",
            "your voice",
          )
        }
        className={THIRD}
      >
        Not me
      </Button>
    </li>
  );
}
