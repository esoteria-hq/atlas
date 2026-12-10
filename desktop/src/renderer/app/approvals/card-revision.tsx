// A waiting card changed in the user's words (`approval.revise`): never a send, and it has Undo.
import { answerOf } from "../../api";
import { use, useState } from "react";
import type { ApprovalCard, ApprovalEdits, ApprovalKind } from "../../../contract/generated";
import { EngineContext } from "../../api/engine-context";
import { reason } from "../../api";
import { Button } from "../../components/ui/button";
import type { KeptOver } from "../../store/card-drafts";
import { fieldLabel } from "./card-parts";

export interface Revision {
  words: string;
  /** Said over Atlas, not clicked: the card says it heard it. */
  spoken: boolean;
  working: boolean;
  problem: string | null;
  appliedRevision?: number;
}

/** `revise` is null where no engine serves the card; unsent `edits` travel with the change. */
export function useRevision(
  cardId: string,
  contentRevision = 1,
  onRevised?: (card: ApprovalCard, overEdits: boolean) => void,
) {
  const engine = use(EngineContext);
  const [revision, setRevision] = useState<Revision | null>(null);
  const revise = (words: string, spoken: boolean, edits?: ApprovalEdits) => {
    if (!engine) return;
    const overEdits = !!edits && Object.keys(edits).length > 0;
    setRevision({ words, spoken, working: true, problem: null });
    engine
      .once("approval.revise", {
        approval_id: cardId,
        words,
        expected_revision: contentRevision,
        ...(overEdits ? { edits } : {}),
      })
      .then(answerOf)
      .then(
        ({ card }) => {
          setRevision({
            words,
            spoken,
            working: false,
            problem: null,
            appliedRevision: card.content_revision ?? 1,
          });
          onRevised?.(card, overEdits);
        },
        (error: unknown) => setRevision({ words, spoken, working: false, problem: reason(error) }),
      );
  };
  const undo = () => {
    if (!engine || revision?.working) return;
    setRevision((now) => now && { ...now, working: true, problem: null });
    engine
      .once("approval.revise_undo", {
        approval_id: cardId,
        expected_revision: revision?.appliedRevision ?? contentRevision,
      })
      .then(
        () => setRevision(null),
        (error: unknown) =>
          setRevision((now) => now && { ...now, working: false, problem: reason(error) }),
      );
  };
  return {
    revision,
    revise: engine ? revise : null,
    undo,
    forget: () => setRevision(null),
  };
}

export function RevisionBar({ revision, onUndo }: { revision: Revision; onUndo: () => void }) {
  if (revision.problem)
    return (
      <p role="alert" className="m-0 text-meta font-medium text-ink">
        {revision.problem}
      </p>
    );
  return (
    <div
      role="status"
      className="flex items-center gap-3 rounded-[10px] bg-paper px-3.5 py-2.5 text-meta text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <span className="min-w-0 flex-1">
        {revision.spoken && <span className="text-ink-3">Heard </span>}“{revision.words}”.{" "}
        <b className="font-medium">
          {revision.working ? "Changing it…" : "Changed. It waits for your yes."}
        </b>
      </span>
      {!revision.working && (
        <Button size="sm" variant="plain" onClick={onUndo}>
          Undo
        </Button>
      )}
    </div>
  );
}

const AND = new Intl.ListFormat("en-US", { type: "conjunction" });
// A field's name inside the line's sentence, where the card's own label won't read as words.
const IN_A_SENTENCE: Record<string, string> = {
  To: "the To line",
  Cc: "the Cc line",
  Bcc: "the Bcc line",
  When: "the time",
  Where: "the place",
  Files: "files",
};
const inASentence = (label: string) => IN_A_SENTENCE[label] ?? `the ${label.toLowerCase()}`;

/** Atlas's newer version took the place of the one under the user's unsent edits: theirs stay in
 * the fields they changed (`kept`), over Atlas's own change to the same field, and the files they
 * took off stay off (`filesOff`). Nothing shows when they had changed nothing. */
export function KeptYours({ kept, filesOff }: { kept: KeptOver; filesOff: boolean }) {
  const named = (fields: readonly string[]) =>
    AND.format([
      ...new Set(fields.map((field) => inASentence(kept.names[field] ?? fieldLabel(field)))),
    ]);
  const files = filesOff ? ["files"] : [];
  const yours = [...kept.yours, ...files];
  if (yours.length === 0 && kept.dropped.length === 0) return null;
  return (
    <p role="status" className="m-0 text-meta text-ink-2">
      Atlas updated this draft.
      {yours.length > 0 && ` Your changes to ${named(yours)} are kept.`}
      {kept.both.length > 0 && ` It changed ${named(kept.both)} too; your words win.`}
      {kept.dropped.length > 0 &&
        ` It no longer has ${named(kept.dropped)}, so your changes there are gone.`}
    </p>
  );
}

const ASK_ANY = "Say what to change, as you would to Atlas";
const CHANGE_EXAMPLE: Record<ApprovalKind, string> = {
  "email.send": "Make it warmer",
  "calendar.change": "Say Thursday instead",
  "google.request": ASK_ANY,
  "microsoft.request": ASK_ANY,
  "slack.send": "Make it warmer",
  "crm.change": "Make the amount $12,000 instead",
  "notes.append": "Add the next step too",
  "imessage.send": "Make it warmer",
  "credits.spend": "Only the first 50 people",
  "instantly.send": "Start on Monday instead",
  "browser.send": "Use my work email instead",
  "app.launch": ASK_ANY,
  "finance.write": "Make it $500 instead",
  "finance.buy": "Buy just one",
  "tool.action": ASK_ANY,
  "sales.quote": "Say fewer people, or 3 months instead",
  "rule.change": "Only for emails from Acme",
  "auto_review.action": ASK_ANY,
  "mac_app.use": ASK_ANY,
  "screen_control.lease": ASK_ANY,
  "skill.save": "Leave out the last step",
  "lessons.offer": ASK_ANY,
};

export function ChangeInWords({
  kind,
  onChange,
  onCancel,
}: {
  kind: ApprovalKind;
  onChange: (words: string) => void;
  onCancel: () => void;
}) {
  const [words, setWords] = useState("");
  return (
    <form
      aria-label="Change it in words"
      className="flex flex-wrap items-center gap-2 border-t border-hair-2 pt-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (words.trim()) onChange(words.trim());
      }}
    >
      <input
        aria-label="What should change?"
        placeholder={CHANGE_EXAMPLE[kind]}
        autoFocus
        value={words}
        onChange={(event) => setWords(event.target.value)}
        className="h-8 min-w-0 flex-1 rounded-[10px] bg-paper-2 px-2.5 text-body shadow-[inset_0_0_0_1px_var(--color-hair)] outline-none focus:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
      />
      <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
        Cancel
      </Button>
      <Button type="submit" size="sm" variant="primary" disabled={!words.trim()}>
        Change it
      </Button>
    </form>
  );
}
